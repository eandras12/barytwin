"""Comprehensive verification suite for TwinForge 3D Spiral 4 (AC-3 & AC-4).

Covers:
- LoopbackEsp32Transport dynamic load-cell (M*cos(theta) + CoM torque), dynamic
  cylindrical magnetic dipole field, and `command_history` recording.
- End-to-end `run_serial_scan()` over `SerialHardwareBridge(LoopbackEsp32Transport())`:
  - Full hardware RPC command sequence (`HOME`, `TARE`, `SET_LED`, `MOVE_TILT`,
    `MOVE_Z`, `MOVE_ROTATE`, `READ_SENSORS`).
  - Strictly monotonic telemetry frames reaching `progress == 1.0`.
  - Valid `DigitalTwinResult` (mass ~0.245 kg, 3D CoM estimated, dipole R^2 > 0.90,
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

from backend.hardware.serial_bridge import (
    COMMAND_TIMEOUTS_S,
    LoopbackEsp32Transport,
    SerialHardwareBridge,
    SerialRpcError,
    SerialSensorSnapshot,
)
import backend.main as main_module
from backend.main import _parse_float_env, app
from backend.models import DigitalTwinResult, GeometryData, TelemetryFrame
from backend.pipeline.grasp_synthesis import synthesize_grasps
from backend.pipeline.orchestrator import (
    CAD_HARDWARE_LOAD_CELL_Z_OFFSET_M,
    CAD_HARDWARE_MAG_SENSOR_AZIMUTH_DEG,
    CAD_HARDWARE_Z_HOME_OFFSET_MM,
    calibrate_empty_table_magnetic_baseline,
    calibrate_empty_table_tilt_tare,
    run_mock_scan,
    run_serial_scan,
)


def test_loopback_transport_dynamic_physics_and_command_history() -> None:
    """LoopbackEsp32Transport records command_history and simulates tilt & dipole physics."""
    transport = LoopbackEsp32Transport()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.0)

    transport.loaded = False
    r_home = bridge.home()
    assert r_home.ok is True

    r_tare = bridge.tare()
    assert r_tare.ok is True
    assert r_tare.sensors.load_cells_g == [0.0, 0.0, 0.0]
    bg_mag = list(r_tare.sensors.mag_uT)

    # MOVE_TILT updates load_cells_g with M * cos(theta) and off-center CoM shift
    transport.loaded = True
    assert bridge.move_z(106.9).ok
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
    assert bridge.move_tilt(0).ok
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
        "MOVE_Z",
        "MOVE_TILT",
        "MOVE_TILT",
        "MOVE_TILT",
        "MOVE_Z",
        "MOVE_ROTATE",
        "MOVE_ROTATE",
    ]
    bridge.close()


def _empty_maps(transport, bridge, offset=0.0):
    transport.loaded = False
    try:
        return dict(
            tilt_tare_map=asyncio.run(calibrate_empty_table_tilt_tare(bridge, z_home_offset_mm=offset)),
            magnetic_baseline_map=asyncio.run(calibrate_empty_table_magnetic_baseline(bridge, z_home_offset_mm=offset)),
        )
    finally:
        transport.loaded = True
        transport.command_history.clear()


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
                **_empty_maps(transport, bridge),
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
        "SET_LED",
        "MOVE_TILT",
        "MOVE_Z",
        "MOVE_ROTATE",
        "READ_SENSORS",
    }
    assert required_cmds.issubset(cmd_set), f"Missing commands: {required_cmds - cmd_set}"
    assert "TARE" not in cmd_set
    assert transport.command_history[:3] == ["HOME", "READ_SENSORS", "SET_LED"]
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
        "com_estimate",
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
    assert result.source == "loopback"
    assert result.physics_com.passed_validation is False
    assert result.physics_com.com_flipped_m is None
    assert result.physics_com.cross_validation_error_mm is None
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

        transport.loaded = False
        assert client.post("/api/hardware/calibrate").status_code == 200
        transport.loaded = True
        transport.command_history.clear()
        # REST POST /api/scan/run routes through serial bridge
        r_scan = client.post(
            "/api/scan/run",
            json={"expected_mode": "serial", "profile_id": "trick_cube", "surface": "acrylic", "seed": 42},
        )
        assert r_scan.status_code == 200
        rest_twin = DigitalTwinResult.model_validate(r_scan.json())
        assert rest_twin.physics_com.mass_kg == pytest.approx(0.245, abs=0.002)
        assert rest_twin.magnetic_xray.dipole.r2 > 0.90
        assert {"HOME", "SET_LED", "MOVE_TILT", "MOVE_Z", "MOVE_ROTATE", "READ_SENSORS"}.issubset(
            set(transport.command_history)
        )

        # WS /ws/telemetry start_scan also routes through serial bridge with monotonic progress
        transport.command_history.clear()
        with client.websocket_connect("/ws/telemetry") as ws:
            ws.send_json(
                {
                    "action": "start_scan",
                    "expected_mode": "serial",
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
            assert ws_result.physics_com.passed_validation is False
            assert ws_result.scan_id != rest_twin.scan_id
            assert ws_result.magnetic_xray.dipole.r2 > 0.90
            assert progresses[0] == pytest.approx(0.08, abs=1e-4)
            assert progresses[-1] == pytest.approx(1.0, abs=1e-4)
            for a, b in zip(progresses, progresses[1:]):
                assert b > a
            assert {"HOME", "SET_LED", "MOVE_TILT", "MOVE_Z", "MOVE_ROTATE", "READ_SENSORS"}.issubset(
                set(transport.command_history)
            )
    finally:
        bridge.close()
        main_module.hardware_manager._clear_calibration()
        main_module.hardware_manager.mode = prev_mode
        main_module.hardware_manager.active_port = prev_port
        main_module.hardware_manager.bridge = prev_bridge
        main_module._latest_twin = prev_twin


def test_hardening_3d_magnetic_baseline_and_skip_tare_and_live_flip() -> None:
    """Verify Bug #6 & #7 fixes: 3D (z, phi) magnetic baseline cancels strong position-dependent
    motor/rail field, skip_tare avoids zeroing loaded table, and flip_callback drives real second sweep."""

    class DistortedEnvLoopback(LoopbackEsp32Transport):
        """Injects a strong position-dependent +/-45 uT background from motors/steel rods."""

        def __init__(self, *, object_present: bool, flipped: bool = False) -> None:
            self.object_present = object_present
            self.flipped = flipped
            super().__init__()

        def _env_bg_uT(self, rotation_deg: float, z_mm: float) -> List[float]:
            phi = math.radians(rotation_deg)
            return [
                21.4 + 35.0 * math.cos(phi) + 0.45 * z_mm,
                -4.8 - 28.0 * math.sin(phi) - 0.30 * z_mm,
                -43.2 + 0.60 * z_mm,
            ]

        def _compute_mag_uT(self, rotation_deg: float, z_mm: float) -> List[float]:
            bg = self._env_bg_uT(rotation_deg, z_mm)
            if not self.object_present:
                return [round(v, 4) for v in bg]
            base = super()._compute_mag_uT(rotation_deg, z_mm)
            # Replace constant Earth background with position-dependent motor/rail field
            return [
                round(base[i] - self._earth_bg_uT[i] + bg[i], 4)
                for i in range(3)
            ]

        def _compute_load_cells_g(self, tilt_deg: float) -> List[float]:
            if not self.object_present:
                return [0, 0, 0]
            if not self.flipped:
                return super()._compute_load_cells_g(tilt_deg)
            orig_com = self._com_m
            # 180 deg X-flip of 60 mm cube: (x, -y, H - z)
            self._com_m = (orig_com[0], -orig_com[1], 0.060 - orig_com[2])
            try:
                return super()._compute_load_cells_g(tilt_deg)
            finally:
                self._com_m = orig_com

    transport = DistortedEnvLoopback(object_present=False)
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.5)
    try:
        # Phase 0: Empty-table 3D (z, phi) magnetic baseline sweep
        transport.loaded = False
        tilt_tare = asyncio.run(calibrate_empty_table_tilt_tare(bridge))
        transport.loaded = True
        baseline = asyncio.run(calibrate_empty_table_magnetic_baseline(bridge))
        assert len(baseline) == 72  # 6 Z heights * 12 angles

        # Place object on table and run scan with skip_tare=True + real flip_callback + 3D baseline
        transport.object_present = True
        transport.command_history.clear()
        flip_called = False

        async def _on_flip() -> bool:
            nonlocal flip_called
            flip_called = True
            transport.flipped = True
            return True

        result = asyncio.run(
            run_serial_scan(
                bridge=bridge,
                profile_id="trick_cube",
                surface="acrylic",
                seed=42,
                skip_tare=True,
                flip_callback=_on_flip,
                magnetic_baseline_map=baseline,
                tilt_tare_map=tilt_tare,
            )
        )

        assert flip_called is True
        assert "TARE" not in transport.command_history  # skip_tare respected!
        assert transport.command_history.count("MOVE_TILT") >= 12  # 5 upright + 0 + 5 flipped + 0
        assert result.physics_com.passed_validation is True
        assert result.physics_com.cross_validation_error_mm < 0.5
        # Despite +/-45 uT position-dependent motor/rail background, 3D baseline recovers dipole < 1.5 mm!
        assert result.magnetic_xray.dipole.r2 > 0.99
        dipole_err_mm = float(
            np.linalg.norm(
                np.array(result.magnetic_xray.dipole.position_m) - np.array([0.018, 0.014, 0.044])
            )
            * 1000.0
        )
        assert dipole_err_mm < 1.5, f"3D baseline dipole error {dipole_err_mm:.3f} mm >= 1.5 mm"
    finally:
        bridge.close()


def test_hardening_angle_dependent_tilt_tare_and_unloaded_guard() -> None:
    """Verify Bug #4 & #5 fixes: angle-dependent empty-table tilt tare eliminates the -15%
    platter-mass & Z-CoM error from a heavy 250g platter+motor, and unloaded table raises cleanly."""

    class HeavyPlatterLoopback(LoopbackEsp32Transport):
        """Simulates a real 250g platter + rotation motor with flat 0 deg HX711 tare only."""

        def __init__(self, *, object_present: bool) -> None:
            self.object_present = object_present
            self._platter_mass_kg = 0.250
            self._platter_com_m = (0.002, -0.001, -0.005)
            self._flat_tare_g: List[float] = [0.0, 0.0, 0.0]
            super().__init__()

        def _platter_forces_g(self, tilt_deg: float) -> List[float]:
            orig_m, orig_c = self._mass_kg, self._com_m
            self._mass_kg, self._com_m = self._platter_mass_kg, self._platter_com_m
            try:
                return super()._compute_load_cells_g(tilt_deg)
            finally:
                self._mass_kg, self._com_m = orig_m, orig_c

        def _compute_load_cells_g(self, tilt_deg: float) -> List[float]:
            f_platter = self._platter_forces_g(tilt_deg)
            if self.object_present:
                f_obj = super()._compute_load_cells_g(tilt_deg)
                raw = [f_platter[i] + f_obj[i] for i in range(3)]
            else:
                raw = f_platter
            return [round(raw[i] - self._flat_tare_g[i], 4) for i in range(3)]

        def write_line(self, line: str) -> None:
            # Capture flat 0 deg tare offset realistically like a real HX711
            if '"TARE"' in line:
                self._flat_tare_g = self._platter_forces_g(0.0)
            super().write_line(line)

    transport = HeavyPlatterLoopback(object_present=False)
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.5)
    try:
        # Phase 0: Empty-table angle-dependent tilt tare
        tilt_tare = asyncio.run(calibrate_empty_table_tilt_tare(bridge))
        assert len(tilt_tare) == 5
        # At 32 deg, flat-tared empty 250g platter reads ~ -38g negative shift!
        assert float(np.sum(tilt_tare[32.0])) < -0.30

        transport.loaded = False
        magnetic = asyncio.run(calibrate_empty_table_magnetic_baseline(bridge))
        transport.loaded = True
        # Unloaded scan MUST fail loudly.
        with pytest.raises(SerialRpcError, match="Invalid or unloaded"):
            asyncio.run(
                run_serial_scan(
                    bridge=bridge,
                    profile_id="trick_cube",
                    surface="acrylic",
                    skip_tare=True,
                    magnetic_baseline_map=magnetic,
                    tilt_tare_map=tilt_tare,
                )
            )

        # Now place 245g object on heavy 250g platter and run scan with tilt_tare_map
        transport.object_present = True
        result = asyncio.run(
            run_serial_scan(
                bridge=bridge,
                profile_id="trick_cube",
                surface="acrylic",
                skip_tare=True,
                tilt_tare_map=tilt_tare,
                magnetic_baseline_map=magnetic,
            )
        )
        # Exact mass (245.0 g) and exact 3D CoM (< 0.5 mm) recovered despite 250g platter!
        assert result.physics_com.mass_kg == pytest.approx(0.245, abs=0.001)
        com_err_mm = float(
            np.linalg.norm(np.array(result.physics_com.com_m) - np.array([0.012, 0.008, 0.039])) * 1000.0
        )
        assert com_err_mm < 0.5, f"Tilt-tared CoM error {com_err_mm:.3f} mm >= 0.5 mm"
    finally:
        bridge.close()


def test_hardening_physical_cad_z_offset_41_25mm_and_180deg_mag_sensor() -> None:
    """Verify exact CAD hardware constants (z_offset=41.25 mm, z_home_offset=36.9 mm, -X Z-tower azimuth=180 deg)."""
    assert CAD_HARDWARE_LOAD_CELL_Z_OFFSET_M == pytest.approx(0.04125, abs=1e-6)
    assert CAD_HARDWARE_Z_HOME_OFFSET_MM == pytest.approx(36.9, abs=1e-4)
    assert CAD_HARDWARE_MAG_SENSOR_AZIMUTH_DEG == pytest.approx(180.0, abs=1e-4)

    class CadGeometryLoopback(LoopbackEsp32Transport):
        def __init__(self) -> None:
            super().__init__(load_cell_z_offset_m=CAD_HARDWARE_LOAD_CELL_Z_OFFSET_M)

        def _compute_mag_uT(self, rotation_deg: float, z_mm: float) -> List[float]:
            # Sensor sits on -X side (180 deg) in lab frame
            phi = math.radians(rotation_deg)
            c, s = math.cos(phi), math.sin(phi)
            px = -self._mag_sensor_radius_m * c
            py = self._mag_sensor_radius_m * s
            pz = z_mm / 1000.0
            rx, ry, rz = px - self._dipole_pos_m[0], py - self._dipole_pos_m[1], pz - self._dipole_pos_m[2]
            rn = math.sqrt(rx * rx + ry * ry + rz * rz)
            mx, my, mz = self._dipole_moment_Am2
            mdr = mx * rx + my * ry + mz * rz
            bx_b = 0.1 * (3.0 * mdr * rx / rn**5 - mx / rn**3)
            by_b = 0.1 * (3.0 * mdr * ry / rn**5 - my / rn**3)
            bz_b = 0.1 * (3.0 * mdr * rz / rn**5 - mz / rn**3)
            bx_l = c * bx_b - s * by_b
            by_l = s * bx_b + c * by_b
            return [round(self._earth_bg_uT[0] + bx_l, 4), round(self._earth_bg_uT[1] + by_l, 4), round(self._earth_bg_uT[2] + bz_b, 4)]

    transport = CadGeometryLoopback()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.5)
    try:
        res = asyncio.run(
            run_serial_scan(
                bridge=bridge,
                profile_id="trick_cube",
                surface="acrylic",
                **_empty_maps(transport, bridge),
                load_cell_z_offset_m=CAD_HARDWARE_LOAD_CELL_Z_OFFSET_M,
                mag_sensor_azimuth_deg=CAD_HARDWARE_MAG_SENSOR_AZIMUTH_DEG,
            )
        )
        com_err_mm = float(np.linalg.norm(np.array(res.physics_com.com_m) - np.array([0.012, 0.008, 0.039])) * 1000.0)
        dip_err_mm = float(np.linalg.norm(np.array(res.magnetic_xray.dipole.position_m) - np.array([0.018, 0.014, 0.044])) * 1000.0)
        assert com_err_mm < 0.5, f"CAD z_offset=41.25mm CoM error {com_err_mm:.3f} mm"
        assert dip_err_mm < 1.5, f"CAD -X sensor (180 deg) dipole error {dip_err_mm:.3f} mm"
    finally:
        bridge.close()


def test_hardening_z_park_before_tilt_and_z_home_offset() -> None:
    """Verify Bug #30 fix: Z-carriage automatically parks high before MOVE_TILT and
    z_home_offset_mm shifts physical Z-axis commands without distorting object-frame z_m."""

    class ZOffsetTrackingLoopback(LoopbackEsp32Transport):
        def __init__(self, z_home_offset_mm: float) -> None:
            self.z_home_offset_mm = z_home_offset_mm
            self.z_at_tilt: List[float] = []
            super().__init__()

        def write_line(self, line: str) -> None:
            if '"MOVE_TILT"' in line and '"target_deg":0.0' not in line and '"target_deg":0,' not in line:
                self.z_at_tilt.append(self.z_mm)
            super().write_line(line)

        def _compute_mag_uT(self, rotation_deg: float, z_mm: float) -> List[float]:
            # Physical rail z_mm = z_home_offset_mm + object_z_mm
            return super()._compute_mag_uT(rotation_deg, z_mm - self.z_home_offset_mm)

    transport = ZOffsetTrackingLoopback(z_home_offset_mm=38.4)
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.5)
    try:
        res = asyncio.run(
            run_serial_scan(
                bridge=bridge,
                profile_id="trick_cube",
                surface="acrylic",
                **_empty_maps(transport, bridge, 38.4),
                z_home_offset_mm=38.4,
                tilt_z_park_mm=70.0,
            )
        )
        # Every non-zero MOVE_TILT must execute with Z parked at 38.4 + 70.0 = 108.4 mm!
        assert len(transport.z_at_tilt) >= 4
        assert all(z >= 108.0 for z in transport.z_at_tilt), f"Z not parked before tilt: {transport.z_at_tilt}"
        dip_err_mm = float(
            np.linalg.norm(np.array(res.magnetic_xray.dipole.position_m) - np.array([0.018, 0.014, 0.044])) * 1000.0
        )
        assert dip_err_mm < 1.5, f"z_home_offset dipole error {dip_err_mm:.3f} mm"
    finally:
        bridge.close()


def test_hardening_fastapi_phase0_calibrate_and_loaded_scan() -> None:
    """Verify Bug #32 fix: POST /api/hardware/calibrate captures empty-table tilt tare +
    3D magnetic baseline, and subsequent POST /api/scan/run automatically sets skip_tare=True
    so an object sitting on the scale is NOT zeroed out."""

    class RealBenchSimLoopback(LoopbackEsp32Transport):
        def __init__(self) -> None:
            self.object_present = False
            self._platter_mass_kg = 0.250
            self._platter_com_m = (0.002, -0.001, -0.005)
            self._flat_tare_g: List[float] = [0.0, 0.0, 0.0]
            super().__init__()

        def _platter_forces_g(self, tilt_deg: float) -> List[float]:
            om, oc = self._mass_kg, self._com_m
            self._mass_kg, self._com_m = self._platter_mass_kg, self._platter_com_m
            try:
                return super()._compute_load_cells_g(tilt_deg)
            finally:
                self._mass_kg, self._com_m = om, oc

        def _compute_load_cells_g(self, tilt_deg: float) -> List[float]:
            fp = self._platter_forces_g(tilt_deg)
            if self.object_present:
                fo = super()._compute_load_cells_g(tilt_deg)
                raw = [fp[i] + fo[i] for i in range(3)]
            else:
                raw = fp
            return [round(raw[i] - self._flat_tare_g[i], 4) for i in range(3)]

        def write_line(self, line: str) -> None:
            if '"TARE"' in line:
                fp0 = self._platter_forces_g(0.0)
                if self.object_present:
                    fo0 = super()._compute_load_cells_g(0.0)
                    self._flat_tare_g = [fp0[i] + fo0[i] for i in range(3)]
                else:
                    self._flat_tare_g = fp0
            super().write_line(line)

    prev_mode = main_module.hardware_manager.mode
    prev_port = main_module.hardware_manager.active_port
    prev_bridge = main_module.hardware_manager.bridge
    prev_tilt_map = main_module.hardware_manager.tilt_tare_map
    prev_mag_map = main_module.hardware_manager.magnetic_baseline_map
    prev_twin = main_module._latest_twin

    transport = RealBenchSimLoopback()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.5)
    try:
        main_module.hardware_manager.mode = "serial"
        main_module.hardware_manager.active_port = "/dev/cu.usbmodem101"
        main_module.hardware_manager.bridge = bridge
        main_module.hardware_manager._clear_calibration()
        client = TestClient(app)

        # 1. Run Phase 0 calibration on EMPTY table via REST API
        r_cal = client.post("/api/hardware/calibrate")
        assert r_cal.status_code == 200
        cal_json = r_cal.json()
        assert cal_json["calibrated"] is True
        assert cal_json["tilt_points"] == 5
        assert cal_json["magnetic_points"] == 72

        # 2. Place object on table and run scan via REST API — must NOT re-tare away the object!
        transport.object_present = True
        transport.command_history.clear()
        r_scan = client.post(
            "/api/scan/run",
            json={"expected_mode": "serial", "profile_id": "trick_cube", "surface": "acrylic", "seed": 42},
        )
        assert r_scan.status_code == 200, r_scan.text
        assert "TARE" not in transport.command_history
        twin = DigitalTwinResult.model_validate(r_scan.json())
        assert twin.physics_com.mass_kg == pytest.approx(0.245, abs=0.002)
        com_err_mm = float(
            np.linalg.norm(np.array(twin.physics_com.com_m) - np.array([0.012, 0.008, 0.039])) * 1000.0
        )
        assert com_err_mm < 0.5
    finally:
        bridge.close()
        main_module.hardware_manager.mode = prev_mode
        main_module.hardware_manager.active_port = prev_port
        main_module.hardware_manager.bridge = prev_bridge
        main_module.hardware_manager.tilt_tare_map = prev_tilt_map
        main_module.hardware_manager.magnetic_baseline_map = prev_mag_map
        main_module._latest_twin = prev_twin


def test_hardening_round7_sim2real_smoothness_locking_and_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Round 7 audit fixes:
    1. MuJoCo solref=0.005 + elliptic cone cuts trick_cube/fabric RMSE from 4.35 mm -> < 1.0 mm.
    2. HOME timeout >= 35 s covers full 120 mm ramped Z-homing.
    3. Only blank env vars may use defaults for sensor geometry.
    4. SerialSensorSnapshot.from_dict rejects malformed vectors.
    5. POST /api/hardware/mode returns 409 when a scan/calibration holds _scan_lock.
    6. Grasp synthesis never emits fake empty-air force-closure grasps on hollow shells.
    """
    # 1. Sim2Real trick_cube x fabric RMSE smoothness regression test
    twin_fab = asyncio.run(run_mock_scan(profile_id="trick_cube", surface="fabric", seed=42))
    assert twin_fab.sim2real.rmse_mm < 1.0, f"Expected <1.0 mm RMSE, got {twin_fab.sim2real.rmse_mm}"
    assert abs(twin_fab.sim2real.mu_k_calibrated - 0.40) < 0.005

    # 2. HOME timeout safety margin
    assert COMMAND_TIMEOUTS_S["HOME"] >= 35.0

    # 3. Safe float env parser
    monkeypatch.setenv("BARYTWIN_Z_HOME_OFFSET_MM", "not_a_number")
    with pytest.raises(ValueError, match="BARYTWIN_Z_HOME_OFFSET_MM"):
        _parse_float_env("BARYTWIN_Z_HOME_OFFSET_MM", 36.9)
    monkeypatch.setenv("BARYTWIN_Z_HOME_OFFSET_MM", "   ")
    assert _parse_float_env("BARYTWIN_Z_HOME_OFFSET_MM", 36.9) == pytest.approx(36.9)
    monkeypatch.setenv("BARYTWIN_Z_HOME_OFFSET_MM", "nan")
    with pytest.raises(ValueError, match="BARYTWIN_Z_HOME_OFFSET_MM"):
        _parse_float_env("BARYTWIN_Z_HOME_OFFSET_MM", 36.9)

    # 4. Malformed sensor array resilience
    with pytest.raises(SerialRpcError, match="sensor snapshot"):
        SerialSensorSnapshot.from_dict({"load_cells_g": [1.0], "mag_uT": None, "accel_mps2": "bad"})

    # 5. Hardware mode switch blocked (HTTP 409) while _scan_lock is held
    class _LockedStub:
        def locked(self) -> bool:
            return True

    prev_lock = main_module._scan_lock
    try:
        main_module._scan_lock = _LockedStub()  # type: ignore[assignment]
        client = TestClient(app)
        r_busy = client.post("/api/hardware/mode", json={"mode": "mock"})
        assert r_busy.status_code == 409
    finally:
        main_module._scan_lock = prev_lock

    # 6. Concave empty-air grasp rejection: two disconnected thin plates facing each other across empty air
    # Left plate X in [-0.040, -0.036], Right plate X in [+0.036, +0.040] -> 72 mm air gap between them
    import trimesh

    left = trimesh.creation.box(extents=[0.004, 0.030, 0.030])
    left.apply_translation([-0.038, 0.0, 0.015])
    right = trimesh.creation.box(extents=[0.004, 0.030, 0.030])
    right.apply_translation([0.038, 0.0, 0.015])
    combined = trimesh.util.concatenate([left, right])
    geom = GeometryData(
        kind="mesh",
        dimensions_m=[0.080, 0.030, 0.030],
        vertices=combined.vertices.tolist(),
        faces=combined.faces.tolist(),
    )
    grasp_res = synthesize_grasps(geometry=geom, com_m=[0.0, 0.0, 0.015], mu_s=0.72, min_width_m=0.050)
    assert grasp_res.candidates == []
    assert grasp_res.best_grasp is None
