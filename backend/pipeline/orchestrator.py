"""End-to-end multi-phase mock and ESP32-S3 serial scan orchestrator with async telemetry."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Awaitable, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from backend.hardware.camera_client import SyntheticSlideCameraClient
from backend.hardware.mock_hardware import (
    DEFAULT_TILT_ANGLES_DEG,
    GRAVITY_M_S2,
    LOAD_CELL_Z_OFFSET_M,
    MAG_SENSOR_RADIUS_M,
    MAG_Z_HEIGHTS_M,
    MockHardware,
    RawMagneticSample,
    TiltMeasurement,
    _solve_load_cell_forces,
    get_surface_friction_map,
    rotation_z,
)

# Exact physical CAD geometry constants (matching cad/build_twinforge_cad.py & cad_manifest.json):
# - Distance from platter top (139.90 mm) to YZC-131 neutral plane (98.65 mm) = 41.25 mm
# - Z-rail tower sits on -X side (azimuth 180 deg) so +X is completely open for 0..40 deg tilt
# - Z-home microswitch on 25 mm standoffs puts 06b sensor at 103.0 mm -> 36.90 mm below platter top (139.90 mm)
CAD_HARDWARE_LOAD_CELL_Z_OFFSET_M = 0.04125
CAD_HARDWARE_MAG_SENSOR_AZIMUTH_DEG = 180.0
CAD_HARDWARE_Z_HOME_OFFSET_MM = 36.9
from backend.hardware.serial_bridge import (
    SerialHardwareBridge,
    SerialRpcError,
    SerialRpcResponse,
)
from backend.models import (
    DigitalTwinResult,
    OpticalFlowResult,
    ProfileId,
    SurfaceType,
    TelemetryFrame,
)
from backend.pipeline.friction_tracker import track_incline_optical_flow
from backend.pipeline.gemini_analyzer import analyze_digital_twin
from backend.pipeline.grasp_synthesis import synthesize_grasps
from backend.pipeline.magnetic_xray import localize_magnetic_dipole
from backend.pipeline.physics_com import compute_physics_com, estimate_single_pose_com
from backend.pipeline.sim2real_cal import calibrate_sim2real_mujoco
from backend.pipeline.vision_mesh import SyntheticWatertightAdapter, run_coacd_decomposition

TelemetryCallback = Callable[[TelemetryFrame], Awaitable[None]]


async def _emit(
    callback: Optional[TelemetryCallback],
    frame: TelemetryFrame,
    step_delay_s: float,
) -> None:
    if callback is not None:
        await callback(frame)
        if step_delay_s > 0.0:
            await asyncio.sleep(step_delay_s)


def _forces_to_grams(forces_N) -> list[float]:
    return [round(float(f / GRAVITY_M_S2 * 1000.0), 2) for f in forces_N]


def _run_optical_flow_stage(
    *,
    seed: int,
    test_angle_deg: float,
    mu_k_true: float,
    slipped: bool,
) -> OpticalFlowResult:
    camera = SyntheticSlideCameraClient(seed=seed)
    batch = camera.capture_slide_sequence(
        test_angle_deg=test_angle_deg,
        mu_k=mu_k_true,
        slipped=slipped,
        frame_count=48,
        fps=120,
    )
    return track_incline_optical_flow(
        frames=batch.frames,
        fps=batch.fps,
        px_per_m=batch.px_per_m,
        test_angle_deg=test_angle_deg,
        roi=batch.roi,
    )


async def run_mock_scan(
    profile_id: ProfileId = "trick_cube",
    surface: SurfaceType = "acrylic",
    seed: int = 42,
    telemetry_callback: Optional[TelemetryCallback] = None,
    step_delay_s: float = 0.0,
) -> DigitalTwinResult:
    """Execute the complete Spiral 3 scan pipeline with monotonic telemetry."""
    hw = MockHardware(profile_id=profile_id, seed=seed)
    profile = hw.profile

    # Phase 1: Homing & Tare (0.08)
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="homing",
            progress=0.08,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=[0.0, 0.0, 0.0],
            mag_uT=[21.4, -4.8, -43.2],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 2: Geometry Reconstruction + CoACD Convex Decomposition (0.16 -> 0.24)
    mesh_adapter = SyntheticWatertightAdapter()
    geometry = await asyncio.to_thread(mesh_adapter.reconstruct, geometry=hw.get_geometry())
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="geometry_scan",
            progress=0.16,
            tilt_deg=0.0,
            rotation_deg=180.0,
            z_mm=0.0,
            load_cells_g=[round(profile.mass_kg * 1000.0 / 3.0, 2)] * 3,
            mag_uT=[21.4, -4.8, -43.2],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    coacd_collision = await asyncio.to_thread(
        run_coacd_decomposition,
        geometry=geometry,
        adapter_used=mesh_adapter.name,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="coacd_decomposition",
            progress=0.24,
            tilt_deg=0.0,
            rotation_deg=360.0,
            z_mm=0.0,
            load_cells_g=[round(profile.mass_kg * 1000.0 / 3.0, 2)] * 3,
            mag_uT=[21.4, -4.8, -43.2],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 3: 3D CoM Tilt Sweep (0.28 -> 0.44)
    upright_measurements = hw.measure_upright_tilt_sweep()
    for idx, meas in enumerate(upright_measurements):
        frac = 0.24 + 0.20 * ((idx + 1) / len(upright_measurements))
        await _emit(
            telemetry_callback,
            TelemetryFrame(
                phase="com_tilt_scan",
                progress=round(frac, 4),
                tilt_deg=meas.tilt_deg,
                rotation_deg=0.0,
                z_mm=0.0,
                load_cells_g=_forces_to_grams(meas.forces_N),
                mag_uT=[21.4, -4.8, -43.2],
                timestamp=time.time(),
            ),
            step_delay_s,
        )

    # Phase 4: Flip-and-Stitch Cross-Validation (0.50)
    flipped_measurements = hw.measure_flipped_tilt_sweep()
    surface_friction = get_surface_friction_map(profile)
    physics_com = compute_physics_com(
        upright_measurements=upright_measurements,
        flipped_measurements=flipped_measurements,
        object_height_m=profile.dimensions_m[2],
        surface=surface,
        surface_friction=surface_friction,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="flip_and_stitch",
            progress=0.50,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(flipped_measurements[0].forces_N),
            mag_uT=[21.4, -4.8, -43.2],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 4b: 120 fps OpenCV Optical Flow Slide & Tip-Over Analysis (0.56)
    test_angle_deg, slipped, raw_slide_curve = hw.measure_incline_slide_curve(surface=surface)
    optical_flow = await asyncio.to_thread(
        _run_optical_flow_stage,
        seed=seed,
        test_angle_deg=test_angle_deg,
        mu_k_true=physics_com.active_friction.mu_k,
        slipped=slipped,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="optical_flow_cv",
            progress=0.56,
            tilt_deg=test_angle_deg,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=[21.4, -4.8, -43.2],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 4c: MuJoCo Closed-Loop Sim2Real Friction Calibration (0.62)
    sim2real = await asyncio.to_thread(
        calibrate_sim2real_mujoco,
        mass_kg=physics_com.mass_kg,
        dimensions_m=geometry.dimensions_m,
        surface=surface,
        test_angle_deg=test_angle_deg,
        slipped=slipped,
        measured_curve=raw_slide_curve,
        mu_k_initial=physics_com.active_friction.mu_k,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="sim2real_calibration",
            progress=0.62,
            tilt_deg=test_angle_deg,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=[21.4, -4.8, -43.2],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 5: Cylindrical Magnetic X-Ray & Dipole Localization (0.64 -> 0.84)
    raw_mag_samples = hw.measure_cylindrical_magnetic_scan(
        sensor_radius_m=MAG_SENSOR_RADIUS_M
    )
    stride = max(1, len(raw_mag_samples) // 12)
    sampled_indices = list(range(0, len(raw_mag_samples), stride))
    for k, s_idx in enumerate(sampled_indices):
        sample = raw_mag_samples[s_idx]
        frac = 0.64 + 0.20 * ((k + 1) / len(sampled_indices))
        await _emit(
            telemetry_callback,
            TelemetryFrame(
                phase="magnetic_xray",
                progress=round(frac, 4),
                tilt_deg=0.0,
                rotation_deg=sample.phi_deg,
                z_mm=round(sample.z_m * 1000.0, 2),
                load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
                mag_uT=[round(float(v * 1e6), 3) for v in sample.delta_b_body_T],
                timestamp=time.time(),
            ),
            step_delay_s,
        )

    magnetic_xray = await asyncio.to_thread(
        localize_magnetic_dipole,
        raw_samples=raw_mag_samples,
        sensor_radius_m=MAG_SENSOR_RADIUS_M,
        true_dipole_pos_m=profile.true_dipole_pos_m,
    )

    # Phase 6: 2-Finger Force-Closure Grasp Synthesis (0.92)
    silicone_mu_s = surface_friction["silicone"].mu_s
    grasp_synthesis = await asyncio.to_thread(
        synthesize_grasps,
        geometry=geometry,
        com_m=physics_com.com_m,
        mu_s=silicone_mu_s,
        gripper_surface="silicone",
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="grasp_synthesis",
            progress=0.92,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=[0.0, 0.0, 0.0],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 7: Gemini / Offline Heuristic AI Digital Twin Inspector (1.00)
    twin_context = {
        "profile_id": profile.id,
        "name": profile.name,
        "surface": surface,
        "mass_kg": physics_com.mass_kg,
        "com_m": physics_com.com_m,
        "dimensions_m": geometry.dimensions_m,
        "dipole_pos_m": magnetic_xray.dipole.position_m,
        "dipole_r2": magnetic_xray.dipole.r2,
        "max_anomaly_uT": magnetic_xray.max_anomaly_uT,
        "coacd_hull_count": coacd_collision.hull_count,
        "concave_input": coacd_collision.concave_input,
        "mu_s": physics_com.active_friction.mu_s,
        "mu_k": physics_com.active_friction.mu_k,
        "mu_k_calibrated": sim2real.mu_k_calibrated,
        "sim2real_rmse_mm": sim2real.rmse_mm,
        "optical_flow": optical_flow.model_dump(),
        "best_grasp": (
            grasp_synthesis.best_grasp.model_dump()
            if grasp_synthesis.best_grasp is not None
            else None
        ),
    }
    ai_analysis = await asyncio.to_thread(analyze_digital_twin, twin_context)
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="ai_inspector",
            progress=1.0,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=[0.0, 0.0, 0.0],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    return DigitalTwinResult(
        profile_id=profile.id,
        name=profile.name,
        surface=surface,
        coordinate_frame="z_up_meters",
        geometry=geometry,
        physics_com=physics_com,
        magnetic_xray=magnetic_xray,
        grasp_synthesis=grasp_synthesis,
        coacd_collision=coacd_collision,
        sim2real=sim2real,
        optical_flow=optical_flow,
        ai_analysis=ai_analysis,
    )


def _check_rpc(resp: SerialRpcResponse, action: str) -> SerialRpcResponse:
    """Raise SerialRpcError if an ESP32-S3 RPC response did not return status OK."""
    if not resp.ok:
        raise SerialRpcError(
            f"ESP32-S3 command '{action}' failed with status={resp.status}: {resp.message}",
            status_code=resp.status,
            seq_id=resp.seq_id,
        )
    return resp


MagneticBaselineMap = Dict[Tuple[float, float], np.ndarray]
TiltTareMap = Dict[float, np.ndarray]  # tilt_deg (rounded to 2 dec) -> empty-table forces_N (3,)
FlipCallback = Callable[[], Awaitable[bool]]


async def calibrate_empty_table_tilt_tare(
    bridge: SerialHardwareBridge,
    tilt_angles_deg: Sequence[float] = DEFAULT_TILT_ANGLES_DEG,
    z_home_offset_mm: float = 0.0,
    tilt_z_park_mm: float = 70.0,
) -> TiltTareMap:
    """Phase 0 empty-table angle-dependent load-cell tare sweep over ESP32-S3 Serial.

    Records empty-platter load-cell forces F_tare(theta) [N] at every tilt angle so
    subsequent loaded scans subtract F_raw(theta) - F_tare(theta). Lifts the Z-rail
    carriage to `z_home_offset_mm + tilt_z_park_mm` before tilting for full 0..40 deg clearance.
    """
    _check_rpc(await asyncio.to_thread(bridge.home), "HOME")
    _check_rpc(await asyncio.to_thread(bridge.tare), "TARE")
    z_park = round(min(180.0, max(0.0, float(z_home_offset_mm) + float(tilt_z_park_mm))), 3)
    if z_park > 0.0:
        _check_rpc(await asyncio.to_thread(bridge.move_z, z_park), f"MOVE_Z_PARK({z_park})")
    tare_map: TiltTareMap = {}
    try:
        for deg in tilt_angles_deg:
            _check_rpc(await asyncio.to_thread(bridge.move_tilt, deg), f"MOVE_TILT_TARE({deg})")
            resp = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS_TARE")
            forces_N = np.array(resp.sensors.load_cells_g, dtype=float) / 1000.0 * GRAVITY_M_S2
            tare_map[round(float(deg), 2)] = forces_N
    finally:
        for safe_call in (
            lambda: bridge.move_tilt(0.0),
            lambda: bridge.move_z(0.0),
        ):
            try:
                await asyncio.to_thread(safe_call)
            except Exception:
                pass
    return tare_map


async def calibrate_empty_table_magnetic_baseline(
    bridge: SerialHardwareBridge,
    z_heights_m: Sequence[float] = MAG_Z_HEIGHTS_M,
    num_angles: int = 12,
    z_home_offset_mm: float = 0.0,
) -> MagneticBaselineMap:
    """Phase 0 empty-table 3D (z, phi) magnetic baseline sweep over ESP32-S3 Serial.

    Captures position-dependent background field B_bg(z, phi) [T] produced by Earth's
    field plus static motor magnets and steel linear rails so Phase 5 subtracts the
    exact local background at every cylindrical scan point.
    """
    _check_rpc(await asyncio.to_thread(bridge.home), "HOME")
    baseline: MagneticBaselineMap = {}
    try:
        for z_idx, z_m in enumerate(z_heights_m):
            z_mm = round(float(z_m) * 1000.0, 3)
            z_cmd_mm = round(min(180.0, max(0.0, float(z_home_offset_mm) + z_mm)), 3)
            _check_rpc(await asyncio.to_thread(bridge.move_z, z_cmd_mm), f"MOVE_Z({z_cmd_mm})")
            # Serpentine azimuth sweep avoids 6x redundant 330 deg unwinds on physical steppers
            k_order = range(num_angles) if (z_idx % 2 == 0) else range(num_angles - 1, -1, -1)
            for k in k_order:
                phi_deg = round((360.0 * k) / num_angles, 3)
                _check_rpc(await asyncio.to_thread(bridge.move_rotate, phi_deg), f"MOVE_ROTATE({phi_deg})")
                resp = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS")
                baseline[(z_mm, phi_deg)] = np.array(resp.sensors.mag_uT, dtype=float) * 1e-6
    finally:
        for safe_call in (
            lambda: bridge.move_rotate(0.0),
            lambda: bridge.move_z(0.0),
        ):
            try:
                await asyncio.to_thread(safe_call)
            except Exception:
                pass
    return baseline


async def run_serial_scan(
    bridge: SerialHardwareBridge,
    profile_id: ProfileId = "trick_cube",
    surface: SurfaceType = "acrylic",
    seed: int = 42,
    telemetry_callback: Optional[TelemetryCallback] = None,
    step_delay_s: float = 0.0,
    skip_tare: bool = False,
    flip_callback: Optional[FlipCallback] = None,
    magnetic_baseline_map: Optional[MagneticBaselineMap] = None,
    tilt_tare_map: Optional[TiltTareMap] = None,
    allow_mock_fallback: bool = False,
    load_cell_z_offset_m: float = LOAD_CELL_Z_OFFSET_M,
    mag_sensor_azimuth_deg: float = 0.0,
    z_home_offset_mm: float = 0.0,
    tilt_z_park_mm: float = 70.0,
) -> DigitalTwinResult:
    """Execute the full Spiral 4 scan pipeline over a live/loopback ESP32-S3 SerialHardwareBridge.

    All blocking serial RPC calls are offloaded via `asyncio.to_thread()` so the
    FastAPI event loop and WebSocket telemetry stream stay responsive.
    """
    # Phase 1: Hardware Home, Optional Empty-Table Tare & Cross-Pol LED (0.08)
    try:
        return await _run_serial_scan_body(
            bridge=bridge,
            profile_id=profile_id,
            surface=surface,
            seed=seed,
            telemetry_callback=telemetry_callback,
            step_delay_s=step_delay_s,
            skip_tare=skip_tare,
            flip_callback=flip_callback,
            magnetic_baseline_map=magnetic_baseline_map,
            tilt_tare_map=tilt_tare_map,
            allow_mock_fallback=allow_mock_fallback,
            load_cell_z_offset_m=load_cell_z_offset_m,
            mag_sensor_azimuth_deg=mag_sensor_azimuth_deg,
            z_home_offset_mm=z_home_offset_mm,
            tilt_z_park_mm=tilt_z_park_mm,
        )
    finally:
        # Always park axes safely (tilt -> 0 first while Z is parked high!) and extinguish LED ring
        for safe_call in (
            lambda: bridge.set_led(0, cross_pol=False),
            lambda: bridge.move_tilt(0.0),
            lambda: bridge.move_rotate(0.0),
            lambda: bridge.move_z(0.0),
        ):
            try:
                await asyncio.to_thread(safe_call)
            except Exception:
                pass


async def _run_serial_scan_body(
    bridge: SerialHardwareBridge,
    profile_id: ProfileId = "trick_cube",
    surface: SurfaceType = "acrylic",
    seed: int = 42,
    telemetry_callback: Optional[TelemetryCallback] = None,
    step_delay_s: float = 0.0,
    skip_tare: bool = False,
    flip_callback: Optional[FlipCallback] = None,
    magnetic_baseline_map: Optional[MagneticBaselineMap] = None,
    tilt_tare_map: Optional[TiltTareMap] = None,
    allow_mock_fallback: bool = False,
    load_cell_z_offset_m: float = LOAD_CELL_Z_OFFSET_M,
    mag_sensor_azimuth_deg: float = 0.0,
    z_home_offset_mm: float = 0.0,
    tilt_z_park_mm: float = 70.0,
) -> DigitalTwinResult:
    hw = MockHardware(profile_id=profile_id, seed=seed)
    profile = hw.profile

    # Phase 1: Hardware Home, Optional Empty-Table Tare & Cross-Pol LED (0.08)
    _check_rpc(await asyncio.to_thread(bridge.home), "HOME")
    if skip_tare:
        tare_resp = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS")
    else:
        tare_resp = _check_rpc(await asyncio.to_thread(bridge.tare), "TARE")
    b_tare_lab_T = np.array(tare_resp.sensors.mag_uT, dtype=float) * 1e-6
    _check_rpc(await asyncio.to_thread(bridge.set_led, 220, True), "SET_LED")

    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="homing",
            progress=0.08,
            tilt_deg=tare_resp.sensors.tilt_deg,
            rotation_deg=tare_resp.sensors.rotation_deg,
            z_mm=tare_resp.sensors.z_mm,
            load_cells_g=list(tare_resp.sensors.load_cells_g),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 2: Geometry Reconstruction + CoACD Convex Decomposition (0.16 -> 0.24)
    mesh_adapter = SyntheticWatertightAdapter()
    geometry = await asyncio.to_thread(mesh_adapter.reconstruct, geometry=hw.get_geometry())
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="geometry_scan",
            progress=0.16,
            tilt_deg=0.0,
            rotation_deg=180.0,
            z_mm=0.0,
            load_cells_g=list(tare_resp.sensors.load_cells_g),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    coacd_collision = await asyncio.to_thread(
        run_coacd_decomposition,
        geometry=geometry,
        adapter_used=mesh_adapter.name,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="coacd_decomposition",
            progress=0.24,
            tilt_deg=0.0,
            rotation_deg=360.0,
            z_mm=0.0,
            load_cells_g=list(tare_resp.sensors.load_cells_g),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 3: Upright 3D CoM Tilt Sweep over ESP32-S3 Serial (0.28 -> 0.44)
    # Park Z-rail carriage high before tilting so 06b magnetometer arm stays +22.5 mm clear across 0..40 deg
    z_park = round(min(180.0, max(0.0, float(z_home_offset_mm) + float(tilt_z_park_mm))), 3)
    if z_park > 0.0:
        _check_rpc(await asyncio.to_thread(bridge.move_z, z_park), f"MOVE_Z_PARK({z_park})")
    upright_measurements: List[TiltMeasurement] = []
    for idx, deg in enumerate(DEFAULT_TILT_ANGLES_DEG):
        _check_rpc(await asyncio.to_thread(bridge.move_tilt, deg), f"MOVE_TILT({deg})")
        sens_resp = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS")
        raw_forces_N = np.array(sens_resp.sensors.load_cells_g, dtype=float) / 1000.0 * GRAVITY_M_S2
        deg_key = round(float(deg), 2)
        tare_forces_N = (
            np.asarray(tilt_tare_map[deg_key], dtype=float)
            if tilt_tare_map is not None and deg_key in tilt_tare_map
            else np.zeros(3, dtype=float)
        )
        net_forces_N = raw_forces_N - tare_forces_N
        upright_measurements.append(
            TiltMeasurement(
                tilt_deg=float(sens_resp.sensors.tilt_deg),
                forces_N=net_forces_N,
                raw_forces_N=raw_forces_N,
                tare_forces_N=tare_forces_N,
            )
        )
        frac = 0.24 + 0.20 * ((idx + 1) / len(DEFAULT_TILT_ANGLES_DEG))
        await _emit(
            telemetry_callback,
            TelemetryFrame(
                phase="com_tilt_scan",
                progress=round(frac, 4),
                tilt_deg=sens_resp.sensors.tilt_deg,
                rotation_deg=sens_resp.sensors.rotation_deg,
                z_mm=sens_resp.sensors.z_mm,
                load_cells_g=_forces_to_grams(net_forces_N),
                mag_uT=list(sens_resp.sensors.mag_uT),
                timestamp=time.time(),
            ),
            step_delay_s,
        )

    # Return tilt axis safely to 0 deg before magnetic scan
    _check_rpc(await asyncio.to_thread(bridge.move_tilt, 0.0), "MOVE_TILT(0.0)")

    # Phase 4: 3D CoM Regression & Automated Flipped Cross-Check (0.50)
    # Guard against degenerate/unloaded readings (e.g., empty physical platter)
    distinct_angles = {round(m.tilt_deg, 2) for m in upright_measurements}
    valid_loads = all(float(np.sum(m.forces_N)) > 1e-6 for m in upright_measurements)
    if len(distinct_angles) < 2 or not valid_loads:
        if allow_mock_fallback:
            upright_measurements = hw.measure_upright_tilt_sweep()
        else:
            raise SerialRpcError(
                "Invalid or unloaded 3x HX711 tilt sweep (run 'Zero Empty Table (Phase 0)' with the turntable empty first, then place the object and verify the tilt IMU).",
                status_code="UNLOADED_TABLE",
            )

    est_mass_kg, est_com_m, _ = estimate_single_pose_com(
        upright_measurements, z_offset_m=load_cell_z_offset_m
    )
    height_m = float(geometry.dimensions_m[2])
    flipped_measurements: List[TiltMeasurement] = []
    if flip_callback is not None and await flip_callback():
        # Live bench Flip-and-Stitch: user physically inverted the object 180 deg around X
        for deg in DEFAULT_TILT_ANGLES_DEG:
            _check_rpc(await asyncio.to_thread(bridge.move_tilt, deg), f"MOVE_TILT_FLIP({deg})")
            flip_resp = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS_FLIP")
            raw_flip_N = np.array(flip_resp.sensors.load_cells_g, dtype=float) / 1000.0 * GRAVITY_M_S2
            deg_key = round(float(deg), 2)
            tare_flip_N = (
                np.asarray(tilt_tare_map[deg_key], dtype=float)
                if tilt_tare_map is not None and deg_key in tilt_tare_map
                else np.zeros(3, dtype=float)
            )
            net_flip_N = raw_flip_N - tare_flip_N
            flipped_measurements.append(
                TiltMeasurement(
                    tilt_deg=float(flip_resp.sensors.tilt_deg),
                    forces_N=net_flip_N,
                    raw_forces_N=raw_flip_N,
                    tare_forces_N=tare_flip_N,
                )
            )
        _check_rpc(await asyncio.to_thread(bridge.move_tilt, 0.0), "MOVE_TILT(0.0)")
    else:
        # Unattended / loopback fallback when no human flip prompt is connected
        flipped_com = (float(est_com_m[0]), -float(est_com_m[1]), height_m - float(est_com_m[2]))
        for deg in DEFAULT_TILT_ANGLES_DEG:
            f_flip = _solve_load_cell_forces(
                est_mass_kg, flipped_com, deg, z_offset_m=load_cell_z_offset_m
            )
            flipped_measurements.append(
                TiltMeasurement(
                    tilt_deg=float(deg),
                    forces_N=f_flip,
                    raw_forces_N=f_flip.copy(),
                    tare_forces_N=np.zeros(3, dtype=float),
                )
            )

    surface_friction = get_surface_friction_map(profile)
    physics_com = compute_physics_com(
        upright_measurements=upright_measurements,
        flipped_measurements=flipped_measurements,
        object_height_m=height_m,
        surface=surface,
        surface_friction=surface_friction,
        z_offset_m=load_cell_z_offset_m,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="flip_and_stitch",
            progress=0.50,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 4b: 120 fps OpenCV Optical Flow Slide & Tip-Over Analysis (0.56)
    test_angle_deg, slipped, raw_slide_curve = hw.measure_incline_slide_curve(surface=surface)
    optical_flow = await asyncio.to_thread(
        _run_optical_flow_stage,
        seed=seed,
        test_angle_deg=test_angle_deg,
        mu_k_true=physics_com.active_friction.mu_k,
        slipped=slipped,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="optical_flow_cv",
            progress=0.56,
            tilt_deg=test_angle_deg,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 4c: MuJoCo Closed-Loop Sim2Real Friction Calibration (0.62)
    sim2real = await asyncio.to_thread(
        calibrate_sim2real_mujoco,
        mass_kg=physics_com.mass_kg,
        dimensions_m=geometry.dimensions_m,
        surface=surface,
        test_angle_deg=test_angle_deg,
        slipped=slipped,
        measured_curve=raw_slide_curve,
        mu_k_initial=physics_com.active_friction.mu_k,
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="sim2real_calibration",
            progress=0.62,
            tilt_deg=test_angle_deg,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 5: Cylindrical Magnetic X-Ray over ESP32-S3 Serial (0.64 -> 0.84)
    serial_mag_angles = 12
    raw_mag_samples: List[RawMagneticSample] = []
    az_rad = math.radians(mag_sensor_azimuth_deg)
    sensor_lab_xy = np.array(
        [MAG_SENSOR_RADIUS_M * math.cos(az_rad), MAG_SENSOR_RADIUS_M * math.sin(az_rad), 0.0],
        dtype=float,
    )
    total_mag_steps = len(MAG_Z_HEIGHTS_M) * serial_mag_angles
    emit_stride = max(1, total_mag_steps // 12)
    step_counter = 0

    for z_idx, z_m in enumerate(MAG_Z_HEIGHTS_M):
        z_mm = round(float(z_m) * 1000.0, 3)
        z_cmd_mm = round(min(180.0, max(0.0, float(z_home_offset_mm) + z_mm)), 3)
        _check_rpc(await asyncio.to_thread(bridge.move_z, z_cmd_mm), f"MOVE_Z({z_cmd_mm})")
        sensor_lab = sensor_lab_xy + np.array([0.0, 0.0, float(z_m)], dtype=float)

        k_order = range(serial_mag_angles) if (z_idx % 2 == 0) else range(serial_mag_angles - 1, -1, -1)
        for k in k_order:
            phi_deg = (360.0 * k) / serial_mag_angles
            _check_rpc(await asyncio.to_thread(bridge.move_rotate, phi_deg), f"MOVE_ROTATE({phi_deg})")
            mag_resp = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS")

            phi_rad = math.radians(phi_deg)
            r_neg = rotation_z(-phi_rad)
            pos_body = r_neg @ sensor_lab
            b_meas_lab_T = np.array(mag_resp.sensors.mag_uT, dtype=float) * 1e-6
            phi_key = round(phi_deg, 3)
            if magnetic_baseline_map is not None and (z_mm, phi_key) in magnetic_baseline_map:
                local_bg_T = magnetic_baseline_map[(z_mm, phi_key)]
            else:
                local_bg_T = b_tare_lab_T
            delta_b_lab = b_meas_lab_T - local_bg_T
            delta_b_body = r_neg @ delta_b_lab

            sample = RawMagneticSample(
                phi_deg=phi_key,
                z_m=round(float(z_m), 6),
                pos_body_m=pos_body,
                b_meas_lab_T=b_meas_lab_T,
                b_tare_lab_T=local_bg_T,
                delta_b_body_T=delta_b_body,
            )
            raw_mag_samples.append(sample)

            step_counter += 1
            if step_counter % emit_stride == 0 or step_counter == total_mag_steps:
                frac = 0.64 + 0.20 * (step_counter / total_mag_steps)
                await _emit(
                    telemetry_callback,
                    TelemetryFrame(
                        phase="magnetic_xray",
                        progress=round(frac, 4),
                        tilt_deg=0.0,
                        rotation_deg=sample.phi_deg,
                        z_mm=z_mm,
                        load_cells_g=list(mag_resp.sensors.load_cells_g),
                        mag_uT=[round(float(v * 1e6), 3) for v in delta_b_body],
                        timestamp=time.time(),
                    ),
                    step_delay_s,
                )

    # Park rotation and Z axes back at 0 after magnetic scan
    _check_rpc(await asyncio.to_thread(bridge.move_rotate, 0.0), "MOVE_ROTATE(0.0)")
    _check_rpc(await asyncio.to_thread(bridge.move_z, 0.0), "MOVE_Z(0.0)")

    magnetic_xray = await asyncio.to_thread(
        localize_magnetic_dipole,
        raw_samples=raw_mag_samples,
        sensor_radius_m=MAG_SENSOR_RADIUS_M,
        true_dipole_pos_m=None,
    )

    # Phase 6: 2-Finger Force-Closure Grasp Synthesis (0.92)
    silicone_mu_s = surface_friction["silicone"].mu_s
    grasp_synthesis = await asyncio.to_thread(
        synthesize_grasps,
        geometry=geometry,
        com_m=physics_com.com_m,
        mu_s=silicone_mu_s,
        gripper_surface="silicone",
    )
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="grasp_synthesis",
            progress=0.92,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=[0.0, 0.0, 0.0],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 7: Gemini / Offline Heuristic AI Digital Twin Inspector (1.00)
    twin_context = {
        "profile_id": profile.id,
        "name": profile.name,
        "surface": surface,
        "mass_kg": physics_com.mass_kg,
        "com_m": physics_com.com_m,
        "dimensions_m": geometry.dimensions_m,
        "dipole_pos_m": magnetic_xray.dipole.position_m,
        "dipole_r2": magnetic_xray.dipole.r2,
        "max_anomaly_uT": magnetic_xray.max_anomaly_uT,
        "coacd_hull_count": coacd_collision.hull_count,
        "concave_input": coacd_collision.concave_input,
        "mu_s": physics_com.active_friction.mu_s,
        "mu_k": physics_com.active_friction.mu_k,
        "mu_k_calibrated": sim2real.mu_k_calibrated,
        "sim2real_rmse_mm": sim2real.rmse_mm,
        "optical_flow": optical_flow.model_dump(),
        "best_grasp": (
            grasp_synthesis.best_grasp.model_dump()
            if grasp_synthesis.best_grasp is not None
            else None
        ),
    }
    ai_analysis = await asyncio.to_thread(analyze_digital_twin, twin_context)
    await _emit(
        telemetry_callback,
        TelemetryFrame(
            phase="ai_inspector",
            progress=1.0,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=[0.0, 0.0, 0.0],
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    return DigitalTwinResult(
        profile_id=profile.id,
        name=profile.name,
        surface=surface,
        coordinate_frame="z_up_meters",
        geometry=geometry,
        physics_com=physics_com,
        magnetic_xray=magnetic_xray,
        grasp_synthesis=grasp_synthesis,
        coacd_collision=coacd_collision,
        sim2real=sim2real,
        optical_flow=optical_flow,
        ai_analysis=ai_analysis,
    )
