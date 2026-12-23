"""Negative controls at the boundary between the API and the instrument."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import math
import threading

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend import main
from backend.hardware.mock_hardware import MockHardware, get_surface_friction_map
from backend.hardware.serial_bridge import LoopbackEsp32Transport, SerialHardwareBridge, SerialRpcError
from backend.models import HardwareModeRequest, ScanRequest
from backend.pipeline.gemini_analyzer import analyze_digital_twin
from backend.pipeline.orchestrator import _acquisition, run_serial_scan
from backend.pipeline.physics_com import compute_physics_com, estimate_single_pose_com


@pytest.fixture
def rig():
    transport = LoopbackEsp32Transport()
    main.hardware_manager.mode = "serial"
    main.hardware_manager.bridge = SerialHardwareBridge(transport)
    transport.loaded = False
    return transport


@pytest.mark.parametrize("key, value", [
    ("load_cells_g", []), ("load_cells_g", [1, False, 2]), ("mag_uT", None),
    ("mag_uT", [1, 2, math.nan]), ("tilt_deg", "0"), ("accel_mps2", [1, 2, math.inf]),
    ("timestamp_ms", -1), ("endstop_z_home", "false"),
])
def test_bad_sensor_frame_never_turns_into_a_sample(rig, monkeypatch, key, value):
    read = rig.read_line

    def corrupt(timeout_s):
        reply = json.loads(read(timeout_s))
        reply["sensors"][key] = value
        return json.dumps(reply)

    monkeypatch.setattr(rig, "read_line", corrupt)
    with pytest.raises(SerialRpcError, match="sensor snapshot"):
        main.hardware_manager.bridge.read_sensors()


@pytest.mark.parametrize("reply", ['{"seq":1.1}', '{"seq":true}', '{"seq":"1"}',
                                   '{"seq":0,"seq":1}', '[]', '{"seq":1,"status":"OK"}'])
def test_invalid_rpc_envelopes_fail_closed(rig, monkeypatch, reply):
    monkeypatch.setattr(rig, "read_line", lambda **_: reply)
    with pytest.raises(SerialRpcError):
        main.hardware_manager.bridge.read_sensors()


def test_no_loaded_retare_or_partial_calibration(rig):
    bridge = main.hardware_manager.bridge
    with pytest.raises(ValueError, match="Incomplete"):
        asyncio.run(run_serial_scan(bridge, magnetic_baseline_map={}, tilt_tare_map={}))
    with pytest.raises(ValueError, match="outside travel"):
        asyncio.run(run_serial_scan(bridge, z_home_offset_mm=80))
    with pytest.raises(SerialRpcError):
        bridge.move_tilt(math.nan)
    assert rig.command_history == []
    rig.loaded = True
    assert bridge.home().ok
    assert bridge.tare().ok
    assert bridge.move_tilt(0).sensors.load_cells_g == [0, 0, 0]
    assert bridge.move_z(120).ok
    assert bridge.move_z(120.01).status == "OUT_OF_RANGE"


def test_recalibration_failure_discards_maps_and_result(rig, monkeypatch):
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 200
    rig.loaded = True
    result = client.post("/api/scan/run", json={"expected_mode": "serial"})
    assert result.status_code == 200
    assert result.json()["source"] == "loopback"
    assert result.json()["physics_com"]["cross_validation_error_mm"] is None
    rig.loaded = False
    # Return a syntactically valid but physically frozen IMU.
    build = rig._build_sensors
    monkeypatch.setattr(rig, "_build_sensors", lambda: dict(build(), tilt_deg=0.0))
    assert client.post("/api/hardware/calibrate").status_code == 503
    assert rig.command_history[-1] == "STOP"
    assert not main.hardware_manager.calibrated
    assert client.get("/api/twin/latest").status_code == 404
    assert client.get("/api/twin/export/urdf").status_code == 404
    assert client.post("/api/scan/run", json={"expected_mode": "serial"}).status_code == 409


def test_failed_parking_never_publishes_success(rig, monkeypatch):
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 200
    rig.loaded = True
    write = rig.write_line

    def reject_park(line):
        req = json.loads(line)
        if req["cmd"] == "MOVE_Z" and req["target_mm"] == 0:
            raise TimeoutError("park timeout")
        write(line)

    monkeypatch.setattr(rig, "write_line", reject_park)
    reply = client.post("/api/scan/run", json={"expected_mode": "serial"})
    assert reply.status_code == 503 and "park timeout" in reply.text
    assert rig.command_history[-1] == "STOP"
    assert main._latest_twin is None and not main.hardware_manager.calibrated


def test_no_unrequested_motors_or_hidden_mock_even_after_disconnect(rig):
    client = TestClient(main.app)
    assert client.post("/api/scan/run", json={}).status_code == 409
    assert client.post("/api/scan/run", json={"expected_mode": "serial"}).status_code == 409
    assert client.get("/api/twin/latest").status_code == 404
    with client.websocket_connect("/ws/telemetry") as ws:
        for msg in [[], {"action": "start_scan", "seed": 1.2}, {"action": "start_scan"}]:
            ws.send_json(msg)
            assert ws.receive_json()["type"] == "error"
        rig.close()
        ws.send_json({"action": "start_scan", "expected_mode": "serial"})
        assert ws.receive_json()["type"] == "error"
    assert not rig.command_history
    assert main._latest_twin is None


def test_mode_switch_excludes_scans_and_calibration(monkeypatch):
    async def race():
        started, finish = asyncio.Event(), asyncio.Event()

        async def hold(_request):
            started.set()
            await finish.wait()

        monkeypatch.setattr(main.hardware_manager, "set_mode", hold)
        switch = asyncio.create_task(main.post_hardware_mode(HardwareModeRequest(mode="mock")))
        await started.wait()
        try:
            for op in (main.post_scan_run(ScanRequest()), main.post_hardware_calibrate()):
                with pytest.raises(main.HTTPException) as exc:
                    await op
                assert exc.value.status_code == 409 and "in progress" in exc.value.detail
        finally:
            finish.set()
            await switch

    asyncio.run(race())


def test_exports_are_bound_to_scan_even_for_same_profile():
    client = TestClient(main.app)
    first = client.get("/api/twin/latest").json()
    current = client.post("/api/scan/run", json={"seed": 15}).json()
    for fmt in ("urdf", "mjcf", "glb", "hull/0.stl"):
        url = "/api/twin/export/" + fmt
        assert client.get(url, params={"scan_id": first["scan_id"]}).status_code == 409
        response = client.get(url, params={"scan_id": current["scan_id"]},
                              headers={"origin": main._origins[0]})
        assert response.status_code == 200
        assert response.headers["X-Scan-ID"] == current["scan_id"]
        assert response.headers["X-Twin-Source"] == "mock"
        exposed = response.headers["access-control-expose-headers"].lower().split(", ")
        assert {"x-scan-id", "x-twin-source", "content-disposition"} <= set(exposed)
    assert client.post("/api/hardware/mode", json={"mode": "mock"}).status_code == 200
    assert client.get("/api/twin/export/glb").status_code == 404


def test_control_origin_restriction(rig):
    client = TestClient(main.app)
    headers = {"origin": "https://unrelated.invalid"}
    assert client.post("/api/hardware/calibrate", headers=headers).status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/telemetry", headers=headers):
            pytest.fail("untrusted origin accepted")
    assert not rig.command_history


def test_invalid_regression_and_incompatible_flipped_mass():
    hw = MockHardware("trick_cube")
    upright = hw.measure_upright_tilt_sweep()
    with pytest.raises(ValueError, match="tilt span"):
        estimate_single_pose_com([upright[0], upright[0]])
    flip = hw.measure_flipped_tilt_sweep()
    for sample in flip:
        sample.forces_N *= 1.1
    result = compute_physics_com(upright, flip, 0.06, "acrylic", get_surface_friction_map(hw.profile))
    assert result.cross_validation_error_mm < 2 and not result.passed_validation
    upright[1].forces_N[:] = np.nan
    with pytest.raises(ValueError, match="force vector"):
        estimate_single_pose_com(upright)


def test_offline_analysis_discloses_limits_after_malformed_response():
    result = analyze_digital_twin(
        {"slipped": False, "max_anomaly_uT": 100, "dipole_r2": 0.99},
        api_key="offline-test", transport=httpx.MockTransport(lambda _: httpx.Response(200, json=[])),
    )
    assert result.provider == "offline_heuristic"
    assert "No kinetic fit" in result.summary
    assert not result.hidden_metal_alert and "Inconclusive" in result.hidden_metal_detail


@pytest.mark.parametrize("line", [
    '{"seq":1,"cmd":"home"}', '{"seq":1,"cmd":"MOVE_Z"}',
    '{"seq":1,"cmd":"MOVE_Z","target_mm":100,"target_mm":10}',
    '{"seq":1,"cmd":"SET_LED","brightness":true}', '{"seq":-1,"cmd":"HOME"}',
    '{"seq":1,"cmd":"MOVE_TILT","target_deg":NaN}', '{"seq":1,"cmd":"HOME","extra":0}',
])
def test_loopback_rejects_malformed_requests(rig, line):
    rig.write_line(line)
    assert json.loads(rig.read_line())["status"] == "INVALID_COMMAND"
    assert not rig.is_homed and rig.command_history == []


def test_loopback_rejects_bad_speeds_and_stop_cuts_light(rig):
    bridge = main.hardware_manager.bridge
    assert bridge.home().ok
    assert bridge.move_z(100, 0).status == "OUT_OF_RANGE"
    assert bridge.move_z(100).ok
    assert bridge.move_tilt(12, -5).status == "OUT_OF_RANGE"
    assert bridge.move_rotate(5, 0).status == "OUT_OF_RANGE"
    assert rig.tilt_deg == rig.rotation_deg == 0
    assert bridge.set_led(100).ok
    assert bridge.stop().state == "FAULT"
    assert rig.led_brightness == 0 and not rig.is_homed


@pytest.mark.parametrize("stuck", [
    {"timestamp_ms": 1000}, {"accel_mps2": [0, 0, 0]}, {"endstop_z_home": True},
    {"endstop_tilt_home": True}, {"accel_mps2": [0, 0, -9.81]},
])
def test_bad_sensor_cannot_establish_phase_zero(rig, monkeypatch, stuck):
    build = rig._build_sensors
    monkeypatch.setattr(rig, "_build_sensors", lambda: dict(build(), **stuck))
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 503
    assert not main.hardware_manager.calibrated and not rig.is_homed


def test_millis_rollover_and_restart(rig):
    bridge = main.hardware_manager.bridge
    rig._timestamp_ms = 2**32 - 20
    assert bridge.read_sensors().ok
    rig._timestamp_ms = 100
    assert bridge.read_sensors().ok
    rig._timestamp_ms = 0
    with pytest.raises(SerialRpcError, match="restart"):
        bridge.read_sensors()


def test_second_command_on_same_socket_is_not_queued(rig):
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 200
    rig.loaded = True
    rig.command_history.clear()
    request = {"action": "start_scan", "expected_mode": "serial"}
    with client.websocket_connect("/ws/telemetry") as ws:
        ws.send_json(request)
        assert ws.receive_json()["type"] == "telemetry"
        ws.send_json(request)
        errors = []
        while True:
            msg = ws.receive_json()
            if msg["type"] == "error":
                errors.append(msg["message"])
            if msg["type"] == "scan_complete":
                break
        assert errors == ["A scan is already in progress."]
    assert rig.command_history.count("HOME") == 1


@pytest.mark.parametrize("mass, com", [
    (0.002, (0, 0, .03)), (1.8, (0, 0, .03)),
    (.245, (.043, 0, .025)), (.245, (.023, 0, .065)),
])
def test_bad_object_rejected_before_magnetic_sweep(rig, mass, com):
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 200
    rig.loaded, rig._mass_kg, rig._com_m = True, mass, com
    rig.command_history.clear()
    response = client.post("/api/scan/run", json={"expected_mode": "serial"})
    assert response.status_code == 503
    assert "MOVE_ROTATE" not in rig.command_history
    assert rig.command_history[-1] == "STOP"
    if mass != .245:
        assert rig.command_history.count("MOVE_TILT") == 1


@pytest.mark.parametrize("fault", ["missing_load", "bad_z_park", "bad_tilt_park", "roll", "overload"])
def test_failed_motion_or_load_cannot_publish_twin(rig, monkeypatch, fault):
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 200
    rig.loaded = True
    rig.command_history.clear()
    if fault == "overload":
        rig._mass_kg, rig._com_m = 1.49, (.021, 0, .05)
    build = rig._build_sensors

    def inject():
        sample = build()
        command = rig.command_history[-1]
        if fault == "missing_load" and "MOVE_ROTATE" in rig.command_history:
            sample["load_cells_g"] = [0, 0, 0]
        if fault == "bad_z_park" and command == "MOVE_Z" and rig.z_mm == 0:
            sample["endstop_z_home"] = False
        if fault == "bad_tilt_park" and command == "MOVE_TILT" and rig.tilt_deg == 0:
            sample["endstop_tilt_home"] = False
        if fault == "roll":
            x, _, z = sample["accel_mps2"]
            sample["accel_mps2"] = [x, 0.8 * z, 0.6 * z]
        return sample

    monkeypatch.setattr(rig, "_build_sensors", inject)
    response = client.post("/api/scan/run", json={"expected_mode": "serial"})
    assert response.status_code == 503
    assert rig.command_history[-1] == "STOP"
    assert main._latest_twin is None and not main.hardware_manager.calibrated


def test_disconnect_during_telemetry_aborts_motion(rig):
    class Socket:
        headers = {}

        def __init__(self):
            self.sent = asyncio.Event()
            self.started = False

        async def accept(self):
            pass

        async def receive_json(self):
            if not self.started:
                self.started = True
                return dict(action="start_scan", expected_mode="serial")
            await self.sent.wait()
            raise WebSocketDisconnect()

        async def send_json(self, frame):
            if frame.get("phase") == "com_tilt_scan":
                self.sent.set()

    async def disconnect():
        await main.post_hardware_calibrate()
        rig.loaded = True
        rig.command_history.clear()
        await asyncio.wait_for(main.websocket_telemetry(Socket()), 5)

    asyncio.run(disconnect())
    assert rig.command_history[-1] == "STOP"
    assert "MOVE_ROTATE" not in rig.command_history
    assert main._latest_twin is None and not main.hardware_manager.calibrated


def test_second_cancel_cannot_remove_queued_stop(rig):
    async def shutdown():
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=1))
        release = threading.Event()
        ready = asyncio.Event()

        async def scan():
            async with _acquisition(main.hardware_manager.bridge):
                # Occupy the only worker, as if a synchronous RPC were finishing.
                loop.run_in_executor(None, release.wait, 3)
                ready.set()
                await asyncio.Future()

        task = asyncio.create_task(scan())
        await asyncio.wait_for(ready.wait(), 2)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(shutdown())
    assert rig.command_history == ["HOME", "STOP"]
    assert rig.state == "FAULT"


def test_unexpected_transport_error_invalidates_result(rig, monkeypatch):
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 200
    rig.loaded = True
    assert client.post("/api/scan/run", json={"expected_mode": "serial"}).status_code == 200

    def fail():
        raise OSError("test I/O failure")

    monkeypatch.setattr(rig, "_build_sensors", fail)
    reply = client.post("/api/scan/run", json={"expected_mode": "serial"})
    assert reply.status_code == 503 and "test I/O failure" not in reply.text
    assert client.get("/api/twin/latest").status_code == 404
    assert not main.hardware_manager.calibrated


def test_calibration_rejects_object_placed_during_empty_sweep(rig, monkeypatch):
    client = TestClient(main.app)
    build = rig._build_sensors

    def place_early():
        if rig.command_history[-1] == "MOVE_ROTATE" and rig.z_mm > 0 and rig.rotation_deg > 0:
            rig.loaded = True
        return build()

    monkeypatch.setattr(rig, "_build_sensors", place_early)
    reply = client.post("/api/hardware/calibrate")
    assert reply.status_code == 503 and "Load changed" in reply.text
    assert rig.command_history[-1] == "STOP"
    assert not main.hardware_manager.calibrated and not main.hardware_manager.tilt_tare_map


@pytest.mark.parametrize("value", ["not_a_number", "nan", "-inf", "80"])
def test_bad_home_override_cannot_start_phase_zero(rig, monkeypatch, value):
    monkeypatch.setenv("BARYTWIN_Z_HOME_OFFSET_MM", value)
    reply = TestClient(main.app).post("/api/hardware/calibrate")
    assert reply.status_code == 503
    assert not rig.command_history and not main.hardware_manager.calibrated


def test_wrong_parameter_names_cannot_select_default_scan(rig):
    client = TestClient(main.app)
    assert client.post("/api/hardware/calibrate").status_code == 200
    rig.command_history.clear()
    request = {"profile": "gaming_mouse", "expected_mode": "serial"}
    assert client.post("/api/scan/run", json=request).status_code == 422
    with client.websocket_connect("/ws/telemetry") as ws:
        ws.send_json(dict(action="start_scan", **request))
        assert ws.receive_json()["type"] == "error"
    assert not rig.command_history


@pytest.mark.parametrize("failure", ["wrong_state", "wrong_seq", "timeout"])
def test_failed_stop_inhibits_home_until_confirmed(rig, monkeypatch, failure):
    bridge = main.hardware_manager.bridge
    read = rig.read_line

    def corrupt_stop(timeout_s):
        reply = json.loads(read(timeout_s))
        if failure == "timeout":
            raise TimeoutError("simulated lost stop reply")
        if failure == "wrong_seq":
            reply["seq"] += 1
        else:
            reply["state"] = "IDLE"
        return json.dumps(reply)

    with monkeypatch.context() as patch:
        patch.setattr(rig, "read_line", corrupt_stop)
        with pytest.raises((SerialRpcError, TimeoutError)):
            bridge.stop()
    with pytest.raises(SerialRpcError) as error:
        bridge.home()
    assert error.value.status_code == "EMERGENCY_STOP"
    assert rig.command_history == ["STOP"]
    assert bridge.stop().state == "FAULT"
    assert bridge.home().ok


def test_second_cancel_waits_for_stop_ack(rig, monkeypatch):
    bridge = main.hardware_manager.bridge
    read = rig.read_line
    release = threading.Event()

    async def run():
        loop = asyncio.get_running_loop()
        waiting = asyncio.Event()
        acquired = asyncio.Event()

        def delay_stop(timeout_s):
            if rig.command_history[-1] == "STOP":
                loop.call_soon_threadsafe(waiting.set)
                assert release.wait(4)
            return read(timeout_s)

        async def scan():
            async with main._exclusive_operation(), _acquisition(bridge):
                acquired.set()
                await asyncio.Future()

        monkeypatch.setattr(rig, "read_line", delay_stop)
        task = asyncio.create_task(scan())
        try:
            await asyncio.wait_for(acquired.wait(), 2)
            task.cancel()
            await asyncio.wait_for(waiting.wait(), 2)
            task.cancel()
            await asyncio.sleep(0)
            assert main._scan_lock.locked() and not task.done()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)
        assert not main._scan_lock.locked()

    asyncio.run(run())
    assert rig.command_history == ["HOME", "STOP"]


def test_cancel_during_home_serialization_prevents_transmission(rig, monkeypatch):
    bridge = main.hardware_manager.bridge
    release = threading.Event()
    encode = json.dumps
    stop = bridge.stop

    async def run():
        loop = asyncio.get_running_loop()
        encoding = asyncio.Event()
        stopping = asyncio.Event()

        def pause_encoder(value, **kwargs):
            if isinstance(value, dict) and value.get("cmd") == "HOME":
                loop.call_soon_threadsafe(encoding.set)
                assert release.wait(5)
            return encode(value, **kwargs)

        def observe_stop():
            loop.call_soon_threadsafe(stopping.set)
            return stop()

        async def scan():
            async with _acquisition(bridge):
                pytest.fail("Cancelled HOME started a scan")

        monkeypatch.setattr(json, "dumps", pause_encoder)
        monkeypatch.setattr(bridge, "stop", observe_stop)
        task = asyncio.create_task(scan())
        try:
            await asyncio.wait_for(encoding.wait(), 2)
            task.cancel()
            await asyncio.wait_for(stopping.wait(), 2)
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 2)

    asyncio.run(run())
    assert rig.command_history == ["STOP"]
    assert rig.state == "FAULT" and not rig.is_homed
