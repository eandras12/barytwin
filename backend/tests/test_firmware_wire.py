"""Cross-language contract test, using the firmware dispatcher instead of a Python echo."""
from pathlib import Path
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend import main as api

from backend.hardware.serial_bridge import SerialHardwareBridge, SerialTransport


class FirmwareProcess(SerialTransport):
    def __init__(self, binary):
        self.process = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    @property
    def is_open(self):
        return self.process.poll() is None

    def close(self):
        self.process.stdin.close()
        assert self.process.wait(timeout=5) == 0
        self.process.stdout.close()

    def write_line(self, line):
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    def read_line(self, timeout_s):
        import select

        assert select.select([self.process.stdout], [], [], min(timeout_s, 3))[0], "Firmware timed out"
        line = self.process.stdout.readline()
        assert line.endswith("\n")
        return line.rstrip("\n")


@pytest.fixture(scope="module")
def firmware_binary(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("firmware")
    compiler = shutil.which("clang++") or shutil.which("g++")
    if not compiler:
        pytest.skip("No native C++20 compiler for firmware wire test")
    src = Path(__file__).resolve().parents[2] / "firmware"
    main = tmp_path / "wire.cpp"
    binary = tmp_path / "wire"
    main.write_text("""
#include <cmath>
#include <iostream>
#include "firmware_controller.h"
int main() {
    twinforge::firmware::FirmwareController device;
    device.init();
    std::string line;
    bool follow = false, loaded = false;
    while (std::getline(std::cin, line)) {
        // Test harness only. No firmware response or decoded payload is replaced.
        if (line == "@empty") { follow = true; loaded = false; continue; }
        if (line == "@load") { follow = true; loaded = true; continue; }
        if (follow) {
            twinforge::contract::RpcRequest request{};
            if (!twinforge::firmware::parse_request_ndjson(line, request)) return 2;
            float angle = device.motion().tilt_deg();
            if (request.cmd == twinforge::contract::CommandType::MOVE_TILT) {
                constexpr float scale = 200.0f * 16 * 3 / 360;
                angle = std::round(request.target_deg * scale) / scale;
            }
            const float a = angle * 0.017453293f;
            const float c = std::cos(a), s = std::sin(a);
            device.sensors().set_simulated_accel_mps2({9.80665f * s, 0, 9.80665f * c});
            // 300 g centered at 42 mm above the load plane. Resolve moments
            // independently on supports at x=+75 and x=-37.5 mm.
            const int front = loaded ? std::lround(420 * (100*c + 112*s)) : 0;
            const int rear = loaded ? std::lround(420 * (100*c - 56*s)) : 0;
            device.sensors().set_simulated_hx711_raw({front, rear, rear});
        }
        std::cout << twinforge::firmware::handle_ndjson_line(device, line) << std::flush;
    }
}
""")
    subprocess.run([compiler, "-std=c++20", "-DTWINFORGE_HOST_TEST", "-I", src / "include",
                    *sorted((src / "src").glob("*.cpp")), main, "-o", binary], check=True, timeout=60)
    return binary


def test_native_firmware_over_ndjson(firmware_binary):
    bridge = SerialHardwareBridge(FirmwareProcess(firmware_binary))
    try:
        assert bridge.move_tilt(12).status == "NOT_HOMED"
        assert bridge.home().ok
        assert bridge.tare().ok
        assert bridge.set_led(100, True).ok
        assert bridge.move_tilt(12).status == "OUT_OF_RANGE"
        assert bridge.move_z(120.01).status == "OUT_OF_RANGE"
        assert bridge.move_z(106.9, 20).ok
        assert bridge.move_tilt(32).ok
        assert bridge.read_sensors().sensors.tilt_deg == pytest.approx(32, abs=0.02)
        assert bridge.move_z(12).status == "OUT_OF_RANGE"
        assert bridge.move_tilt(0).ok
        assert bridge.move_z(0).ok
        for deg in range(5, 361, 5):
            moved = bridge.move_rotate(deg)
            assert moved.ok and abs(moved.sensors.rotation_deg - deg) <= 0.057
        assert bridge.read_sensors().sensors.rotation_deg == 360
        assert bridge.stop().status == "EMERGENCY_STOP"
        assert bridge.move_rotate(0).status == "NOT_HOMED"
        assert bridge.home().ok
    finally:
        bridge.close()


@pytest.fixture
def native_rig(firmware_binary):
    process = FirmwareProcess(firmware_binary)
    api.hardware_manager.mode = "serial"
    api.hardware_manager.bridge = SerialHardwareBridge(process)
    try:
        yield process
    finally:
        process.close()


def test_native_frozen_imu_blocks_calibration(native_rig):
    # Default test IMU stays horizontal even when the motor turns.
    reply = TestClient(api.app).post("/api/hardware/calibrate")
    assert reply.status_code == 503 and "accelerometer" in reply.text
    assert not api.hardware_manager.calibrated


def test_api_with_native_firmware_and_independent_loads(native_rig):
    client = TestClient(api.app)
    native_rig.write_line("@empty")
    calibration = client.post("/api/hardware/calibrate")
    assert calibration.status_code == 200, calibration.text
    assert calibration.json()["tilt_points"] == 5
    assert calibration.json()["magnetic_points"] == 72
    native_rig.write_line("@load")
    result = client.post("/api/scan/run", json={"expected_mode": "serial"})
    assert result.status_code == 200, result.text
    twin = result.json()
    assert twin["source"] == "loopback"
    assert twin["physics_com"]["mass_kg"] == pytest.approx(0.300, abs=0.00001)
    assert twin["physics_com"]["com_m"] == pytest.approx([0, 0, 0.030], abs=0.00001)
    assert not twin["physics_com"]["passed_validation"]
    assert twin["magnetic_xray"]["dipole"] is None
    native_rig.write_line("@empty")
    assert client.post("/api/scan/run", json={"expected_mode": "serial"}).status_code == 503
    assert client.get("/api/twin/latest").status_code == 404


def test_serial_bridge_stop_bypasses_inflight_move_lock():
    """Concurrent STOP must write to the wire immediately while MOVE_Z is blocked in read_line()."""
    import json
    import threading
    import time
    from collections import deque

    class BlockingMoveTransport:
        def __init__(self) -> None:
            self._open = True
            self._move_started = threading.Event()
            self._stop_arrived = threading.Event()
            self._stop_sent_at: float | None = None
            self._replies: deque[str] = deque()
            self._move_seq: int | None = None

        @property
        def is_open(self) -> bool:
            return self._open

        def write_line(self, line: str) -> None:
            req = json.loads(line)
            if req["cmd"] == "MOVE_Z":
                self._move_seq = req["seq"]
                self._move_started.set()
            elif req["cmd"] == "STOP":
                self._stop_sent_at = time.monotonic()
                snap = {
                    "tilt_deg": 0.0, "rotation_deg": 0.0, "z_mm": 0.0,
                    "load_cells_g": [0.0, 0.0, 0.0], "mag_uT": [0.0, 0.0, 0.0],
                    "accel_mps2": [0.0, 0.0, 9.80665], "endstop_tilt_home": True,
                    "endstop_z_home": True, "timestamp_ms": 100,
                }
                # Device aborts the in-flight MOVE_Z first, then replies to STOP
                self._replies.append(json.dumps({
                    "seq": self._move_seq, "status": "EMERGENCY_STOP",
                    "state": "FAULT", "sensors": snap, "message": "aborted_by_usb_stop",
                }))
                self._replies.append(json.dumps({
                    "seq": req["seq"], "status": "EMERGENCY_STOP",
                    "state": "FAULT", "sensors": snap, "message": "steppers_disabled_rehome_required",
                }))
                self._stop_arrived.set()

        def read_line(self, timeout_s: float) -> str:
            if not self._replies:
                assert self._stop_arrived.wait(timeout=min(timeout_s, 1.0)), "STOP was blocked by _lock!"
            return self._replies.popleft()

        def close(self) -> None:
            self._open = False

    transport = BlockingMoveTransport()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.0)
    move_result = {}

    def run_move() -> None:
        move_result["resp"] = bridge.move_z(110.0)

    t = threading.Thread(target=run_move)
    t.start()
    assert transport._move_started.wait(timeout=1.0)
    t0 = time.monotonic()
    stop_resp = bridge.stop()
    t.join(timeout=1.0)

    assert not t.is_alive()
    assert transport._stop_sent_at is not None
    assert (transport._stop_sent_at - t0) < 0.05, "STOP must hit the wire immediately (< 50 ms)"
    assert move_result["resp"].status == "EMERGENCY_STOP"
    assert stop_resp.status == "EMERGENCY_STOP"
    assert stop_resp.seq_id != move_result["resp"].seq_id


def test_stop_before_unwritten_home_never_transmits_home(firmware_binary):
    """Forced-timing race: STOP arriving while HOME holds _lock before _write_lock must cancel HOME."""
    import json
    import threading
    import time
    from backend.hardware.serial_bridge import SerialRpcError

    proc = FirmwareProcess(firmware_binary)
    sent_cmds: list[str] = []
    orig_write = proc.write_line

    def tracking_write(line: str) -> None:
        if line.startswith("{"):
            sent_cmds.append(json.loads(line)["cmd"])
        orig_write(line)

    proc.write_line = tracking_write  # type: ignore[method-assign]
    bridge = SerialHardwareBridge(proc, timeout_s=2.0)

    home_entered_lock = threading.Event()
    release_home = threading.Event()
    orig_lock = bridge._lock

    class PausingLock:
        def acquire(self, blocking: bool = True, timeout: float = -1):
            return orig_lock.acquire(blocking, timeout)

        def release(self) -> None:
            orig_lock.release()

        def __enter__(self):
            orig_lock.acquire()
            if not home_entered_lock.is_set():
                home_entered_lock.set()
                release_home.wait(timeout=2.0)
            return self

        def __exit__(self, *exc):
            orig_lock.release()

    bridge._lock = PausingLock()  # type: ignore[assignment]
    home_exc: list[BaseException] = []

    def run_home() -> None:
        try:
            bridge.home()
        except BaseException as exc:  # noqa: BLE001
            home_exc.append(exc)

    try:
        t = threading.Thread(target=run_home)
        t.start()
        assert home_entered_lock.wait(timeout=2.0)
        stop_resp_holder: list[object] = []

        def run_stop() -> None:
            stop_resp_holder.append(bridge.stop())

        ts = threading.Thread(target=run_stop)
        ts.start()
        # Wait until STOP has written to the wire and latched _cancel_before_write
        deadline = time.monotonic() + 2.0
        while "STOP" not in sent_cmds and time.monotonic() < deadline:
            time.sleep(0.002)
        assert sent_cmds == ["STOP"], f"Expected STOP on wire first, got {sent_cmds}"
        release_home.set()
        t.join(timeout=2.0)
        ts.join(timeout=2.0)
        assert not t.is_alive() and not ts.is_alive()
        assert len(home_exc) == 1 and isinstance(home_exc[0], SerialRpcError)
        assert home_exc[0].status_code == "EMERGENCY_STOP"
        assert sent_cmds == ["STOP"], f"Stale HOME must NEVER be written after STOP! got {sent_cmds}"
        assert stop_resp_holder[0].status == "EMERGENCY_STOP"  # type: ignore[attr-defined]
        # Verify firmware remains in FAULT / NOT_HOMED (motors did NOT re-enable!)
        assert bridge.move_z(10.0).status == "NOT_HOMED"
    finally:
        bridge.close()


def test_disconnect_before_home_enters_bridge_revokes_worker(native_rig, monkeypatch):
    """Stop a real ASGI scan while its sole worker is still outside the bridge."""
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    import json
    import threading

    from backend.hardware.serial_bridge import SerialRpcError

    bridge = api.hardware_manager.bridge
    native_rig.write_line("@empty")
    assert TestClient(api.app).post("/api/hardware/calibrate").status_code == 200
    native_rig.write_line("@load")
    sent = []
    original_write = native_rig.write_line
    original_home = bridge.home
    errors = []

    def record(line):
        sent.append(json.loads(line)["cmd"])
        original_write(line)

    monkeypatch.setattr(native_rig, "write_line", record)

    async def disconnect():
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=1))
        paused = asyncio.Event()
        resume = threading.Event()

        def delayed_home():
            loop.call_soon_threadsafe(paused.set)
            assert resume.wait(5)
            try:
                return original_home()
            except SerialRpcError as exc:
                errors.append(exc.status_code)
                raise

        monkeypatch.setattr(bridge, "home", delayed_home)
        events = asyncio.Queue()
        outgoing = []

        async def send(event):
            outgoing.append(event["type"])

        scope = dict(type="websocket", path="/ws/telemetry", scheme="ws",
                     headers=[], query_string=b"", root_path="", subprotocols=[])
        task = asyncio.create_task(api.app(scope, events.get, send))
        try:
            await events.put({"type": "websocket.connect"})
            await events.put({"type": "websocket.receive", "text": json.dumps(
                {"action": "start_scan", "expected_mode": "serial"}
            )})
            await asyncio.wait_for(paused.wait(), 2)
            await events.put({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(task, 2)
            assert outgoing == ["websocket.accept"]
            assert sent == ["STOP"]
            assert not api.hardware_manager.calibrated and not api._scan_lock.locked()
        finally:
            resume.set()
            await loop.shutdown_default_executor()

    asyncio.run(disconnect())
    assert errors == ["EMERGENCY_STOP"]
    assert sent == ["STOP"]
    assert bridge.move_z(10).status == "NOT_HOMED"
    # A new command outside the cancelled acquisition can still recover.
    assert original_home().ok
    assert sent == ["STOP", "MOVE_Z", "HOME"]


def test_stop_writes_before_taking_reader_even_when_idle(native_rig, monkeypatch):
    """A check-then-release of the idle reader used to let a whole HOME overtake STOP."""
    import json

    bridge = api.hardware_manager.bridge
    reader = bridge._lock
    original = native_rig.write_line
    frames = []

    def record(line):
        frames.append(json.loads(line))
        original(line)

    class Reader:
        def acquire(self, *args, **kwargs):
            assert frames and frames[0]["cmd"] == "STOP", "STOP checked the reader before writing"
            return reader.acquire(*args, **kwargs)

        def __enter__(self):
            return self.acquire()

        def __exit__(self, *exc):
            reader.release()

    monkeypatch.setattr(native_rig, "write_line", record)
    monkeypatch.setattr(bridge, "_lock", Reader())
    reply = bridge.stop()
    assert reply.status == "EMERGENCY_STOP" and reply.seq_id == frames[0]["seq"]


def test_parallel_stops_keep_their_own_replies(native_rig):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    bridge = api.hardware_manager.bridge
    start = Barrier(8)

    def send_stop(_):
        start.wait(timeout=3)
        return bridge.stop()

    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(send_stop, range(8)))
    assert {r.seq_id for r in replies} == set(range(1, 9))
    assert all((r.status, r.state) == ("EMERGENCY_STOP", "FAULT") for r in replies)
    assert bridge.home().ok
