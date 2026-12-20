"""Comprehensive verification suite for TwinForge 3D Spiral 4 (AC-3 & AC-4).

Covers:
- LoopbackEsp32Transport dynamic load-cell (M*cos(theta) + CoM torque), dynamic
  cylindrical magnetic dipole field, and `command_history` recording.
- End-to-end `run_serial_scan()` over `SerialHardwareBridge(LoopbackEsp32Transport())`:
  - Full hardware RPC command sequence (`HOME`, `TARE`, `SET_LED`, `MOVE_TILT`,
    `MOVE_Z`, `MOVE_ROTATE`, `READ_SENSORS`).
  - Strictly monotonic telemetry frames reaching `progress == 1.0`.
  - Valid `DigitalTwinResult` (mass ~0.245 kg, 3D CoM validated, dipole R^2 > 0.90,
    CoACD hulls, MuJoCo Sim2Real, OpenCV Optical Flow, Force-Closure grasps, AI inspector).
- FastAPI `POST /api/scan/run` and `WS /ws/telemetry` routing to `run_serial_scan()`
  when `hardware_manager.mode == "serial"` and connected, plus final `version == "1.6.0"`.
"""

from __future__ import annotations

import asyncio
import math
from typing import List

from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.hardware.serial_bridge import LoopbackEsp32Transport, SerialHardwareBridge
import backend.main as main_module
from backend.main import app
from backend.models import DigitalTwinResult, TelemetryFrame
from backend.pipeline.orchestrator import run_serial_scan


def test_loopback_transport_dynamic_physics_and_command_history() -> None:
    """LoopbackEsp32Transport records command_history and simulates tilt & dipole physics."""
    transport = LoopbackEsp32Transport()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.0)

    r_home = bridge.home()
    assert r_home.ok is True

    r_tare = bridge.tare()
    assert r_tare.ok is True
    assert r_tare.sensors.load_cells_g == [0.0, 0.0, 0.0]
    bg_mag = list(r_tare.sensors.mag_uT)

    # MOVE_TILT updates load_cells_g with M * cos(theta) and off-center CoM shift
    r_tilt0 = bridge.move_tilt(0.0)
    assert r_tilt0.ok is True
    assert sum(r_tilt0.sensors.load_cells_g) == pytest.approx(245.0, abs=0.05)

    r_tilt32 = bridge.move_tilt(32.0)
    assert r_tilt32.ok is True
    expected_32_g = 245.0 * math.cos(math.radians(32.0))
    assert sum(r_tilt32.sensors.load_cells_g) == pytest.approx(expected_32_g, abs=0.05)
    # Off-center +X CoM + z_cm * tan(theta) shifts weight strongly onto cell 0 (+X)
    assert r_tilt32.sensors.load_cells_g[0] > r_tilt32.sensors.load_cells_g[1]
    assert r_tilt32.sensors.load_cells_g[1] > r_tilt32.sensors.load_cells_g[2]

    # MOVE_Z and MOVE_ROTATE update mag_uT with dipole field + Earth background
    r_z = bridge.move_z(44.0)
    assert r_z.ok is True
    r_rot0 = bridge.move_rotate(0.0)
    assert r_rot0.ok is True
    r_rot90 = bridge.move_rotate(90.0)
    assert r_rot90.ok is True
    assert r_rot0.sensors.mag_uT != bg_mag
    assert r_rot90.sensors.mag_uT != r_rot0.sensors.mag_uT

    assert transport.command_history == [
        "HOME",
        "TARE",
        "MOVE_TILT",
        "MOVE_TILT",
        "MOVE_Z",
        "MOVE_ROTATE",
        "MOVE_ROTATE",
    ]
    bridge.close()


def test_ac3_run_serial_scan_end_to_end_on_loopback() -> None:
    """AC-3: run_serial_scan executes real RPC sequence, monotonic telemetry, and valid DigitalTwinResult."""
    transport = LoopbackEsp32Transport()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.5)
    frames: List[TelemetryFrame] = []

    async def _collect(frame: TelemetryFrame) -> None:
        frames.append(frame)

    try:
        result = asyncio.run(
            run_serial_scan(
                bridge=bridge,
                profile_id="trick_cube",
                surface="acrylic",
                seed=42,
                telemetry_callback=_collect,
                step_delay_s=0.0,
            )
        )
    finally:
        bridge.close()

    # 1. Verify full hardware command sequence executed over serial bridge
    cmd_set = set(transport.command_history)
    required_cmds = {
        "HOME",
        "TARE",
        "SET_LED",
        "MOVE_TILT",
        "MOVE_Z",
        "MOVE_ROTATE",
        "READ_SENSORS",
    }
    assert required_cmds.issubset(cmd_set), f"Missing commands: {required_cmds - cmd_set}"
    assert transport.command_history[:3] == ["HOME", "TARE", "SET_LED"]
    assert transport.command_history.count("MOVE_TILT") >= 6  # 5 sweep angles + return to 0
    assert transport.command_history.count("MOVE_Z") >= 7     # 6 Z heights + return to 0
    assert transport.command_history.count("MOVE_ROTATE") >= 72
    assert transport.command_history.count("READ_SENSORS") >= 77

    # 2. Verify strictly monotonic telemetry frames from 0.08 to 1.0
    assert len(frames) >= 18
    progresses = [f.progress for f in frames]
    assert progresses[0] == pytest.approx(0.08, abs=1e-4)
    assert progresses[-1] == pytest.approx(1.0, abs=1e-4)
    for a, b in zip(progresses, progresses[1:]):
        assert b > a, f"Telemetry progress must be strictly monotonic: {progresses}"

    phases = {f.phase for f in frames}
    assert {
        "homing",
        "geometry_scan",
        "coacd_decomposition",
        "com_tilt_scan",
        "flip_and_stitch",
        "optical_flow_cv",
        "sim2real_calibration",
        "magnetic_xray",
        "grasp_synthesis",
        "ai_inspector",
    }.issubset(phases)

    # 3. Verify complete, physically accurate DigitalTwinResult
    assert isinstance(result, DigitalTwinResult)
    assert result.profile_id == "trick_cube"
    assert result.coordinate_frame == "z_up_meters"

    # Mass & 3D CoM from LoopbackEsp32Transport load cells
    assert result.physics_com.mass_kg == pytest.approx(0.245, abs=0.002)
    com_err_mm = float(
        np.linalg.norm(np.array(result.physics_com.com_m) - np.array([0.012, 0.008, 0.039])) * 1000.0
    )
    assert com_err_mm < 1.0, f"Serial CoM error {com_err_mm:.3f} mm >= 1.0 mm"
    assert result.physics_com.passed_validation is True
    assert result.physics_com.tilt_regression_r2 > 0.99

    # Magnetic dipole localization from LoopbackEsp32Transport cylindrical scan
    assert result.magnetic_xray.dipole.r2 > 0.90
    dipole_err_mm = float(
        np.linalg.norm(
            np.array(result.magnetic_xray.dipole.position_m) - np.array([0.018, 0.014, 0.044])
        )
        * 1000.0
    )
    assert dipole_err_mm < 2.0, f"Serial dipole error {dipole_err_mm:.3f} mm >= 2.0 mm"
    assert result.magnetic_xray.max_anomaly_uT > 0.5

    # CoACD, MuJoCo Sim2Real, OpenCV Optical Flow, Force-Closure Grasp, AI Analysis
    assert result.coacd_collision.hull_count >= 1
    assert result.coacd_collision.total_volume_cm3 > 0.0
    assert result.sim2real.engine == "mujoco"
    assert result.sim2real.rmse_mm < 5.0
    assert result.optical_flow.fps == 120
    assert result.optical_flow.tracked_features >= 15
    assert result.optical_flow.slip_detected is True
    assert result.grasp_synthesis.best_grasp is not None
    assert result.grasp_synthesis.best_grasp.force_closure is True
    assert result.ai_analysis.provider == "offline_heuristic"
    assert result.ai_analysis.hidden_metal_alert is True


def test_ac3_fastapi_rest_and_ws_route_serial_mode_and_v160() -> None:
    """FastAPI routes POST /api/scan/run and WS /ws/telemetry via run_serial_scan in serial mode."""
    prev_mode = main_module.hardware_manager.mode
    prev_port = main_module.hardware_manager.active_port
    prev_bridge = main_module.hardware_manager.bridge
    prev_twin = main_module._latest_twin

    transport = LoopbackEsp32Transport()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.5)
    try:
        main_module.hardware_manager.mode = "serial"
        main_module.hardware_manager.active_port = "/dev/cu.usbmodem101"
        main_module.hardware_manager.bridge = bridge

        client = TestClient(app)

        # Health reports serial mode and final V1.6.0 release version
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok", "mode": "serial", "version": "1.6.0"}

        # REST POST /api/scan/run routes through serial bridge
        r_scan = client.post(
            "/api/scan/run",
            json={"profile_id": "trick_cube", "surface": "acrylic", "seed": 42},
        )
        assert r_scan.status_code == 200
        rest_twin = DigitalTwinResult.model_validate(r_scan.json())
        assert rest_twin.physics_com.mass_kg == pytest.approx(0.245, abs=0.002)
        assert rest_twin.magnetic_xray.dipole.r2 > 0.90
        assert {"HOME", "TARE", "SET_LED", "MOVE_TILT", "MOVE_Z", "MOVE_ROTATE", "READ_SENSORS"}.issubset(
            set(transport.command_history)
        )

        # WS /ws/telemetry start_scan also routes through serial bridge with monotonic progress
        transport.command_history.clear()
        with client.websocket_connect("/ws/telemetry") as ws:
            ws.send_json(
                {
                    "action": "start_scan",
                    "profile_id": "trick_cube",
                    "surface": "acrylic",
                    "seed": 42,
                }
            )
            progresses: List[float] = []
            ws_result = None
            for _ in range(120):
                msg = ws.receive_json()
                if msg["type"] == "telemetry":
                    progresses.append(msg["progress"])
                elif msg["type"] == "scan_complete":
                    ws_result = DigitalTwinResult.model_validate(msg["result"])
                    break

            assert ws_result is not None
            assert ws_result.physics_com.passed_validation is True
            assert ws_result.magnetic_xray.dipole.r2 > 0.90
            assert progresses[0] == pytest.approx(0.08, abs=1e-4)
            assert progresses[-1] == pytest.approx(1.0, abs=1e-4)
            for a, b in zip(progresses, progresses[1:]):
                assert b > a
            assert {"HOME", "TARE", "SET_LED", "MOVE_TILT", "MOVE_Z", "MOVE_ROTATE", "READ_SENSORS"}.issubset(
                set(transport.command_history)
            )
    finally:
        bridge.close()
        main_module.hardware_manager.mode = prev_mode
        main_module.hardware_manager.active_port = prev_port
        main_module.hardware_manager.bridge = prev_bridge
        main_module._latest_twin = prev_twin
