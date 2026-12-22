"""End-to-end multi-phase mock and ESP32-S3 serial scan orchestrator with async telemetry."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging
import math
import time
from typing import AsyncIterator, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.spatial import ConvexHull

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
    MAX_Z_MM,
    MIN_TILT_PARK_Z_MM,
    SerialHardwareBridge,
    SerialSensorSnapshot,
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
from backend.pipeline.physics_com import compute_physics_com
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
    source = "mock"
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
        "source": source,
        "synthetic_inputs": ["geometry", "surface_friction", "camera", "slide_curve"],
        "slipped": sim2real.slipped,
        "flip_passed": physics_com.passed_validation,
        "profile_id": profile.id,
        "name": profile.name,
        "surface": surface,
        "mass_kg": physics_com.mass_kg,
        "com_m": physics_com.com_m,
        "dimensions_m": geometry.dimensions_m,
        "dipole_pos_m": magnetic_xray.dipole.position_m if magnetic_xray.dipole else None,
        "dipole_r2": magnetic_xray.dipole.r2 if magnetic_xray.dipole else 0.0,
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
        source=source,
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


def _z_command(offset_mm: float, height_mm: float) -> float:
    value = offset_mm + height_mm
    if not 0 <= offset_mm or not 0 <= value <= MAX_Z_MM:
        raise ValueError(f"Z target outside travel range: {value} mm.")
    return round(value, 3)


def _park_height(offset_mm: float, park_mm: float) -> float:
    return max(MIN_TILT_PARK_Z_MM, _z_command(offset_mm, park_mm))


def _verify_pose(snapshot: SerialSensorSnapshot, tilt: float, z: float, rotation: float = 0.0) -> None:
    # IMU tolerance is provisional. Z and rotation are step estimates, not encoders.
    ax, ay, az = snapshot.accel_mps2
    measured = math.degrees(math.atan2(ax, math.hypot(ay, az)))
    if (not 0.8 * GRAVITY_M_S2 <= math.hypot(ax, ay, az) <= 1.2 * GRAVITY_M_S2
            or abs(math.degrees(math.atan2(ay, az))) > 2.0
            or abs(measured - snapshot.tilt_deg) > 1.0
            or (tilt == 0 and not snapshot.endstop_tilt_home)
            or (z == 0 and not snapshot.endstop_z_home)
            or (tilt > 2 and snapshot.endstop_tilt_home)
            or (z > 2 and snapshot.endstop_z_home)):
        raise SerialRpcError("Inconsistent accelerometer or endstop.", status_code="SENSOR_FAULT")
    if (abs(snapshot.tilt_deg - tilt) > 1.0 or abs(snapshot.z_mm - z) > 0.1
            or abs(snapshot.rotation_deg - rotation) > 0.1):
        raise SerialRpcError("Reported pose differs from target.", status_code="SENSOR_FAULT")


@asynccontextmanager
async def _acquisition(bridge: SerialHardwareBridge) -> AsyncIterator[None]:
    """Only acknowledge a completed sweep after a verified return to rest."""
    try:
        home = _check_rpc(await asyncio.to_thread(bridge.home), "HOME")
        _verify_pose(home.sensors, 0, 0)
        yield
        level = _check_rpc(await asyncio.to_thread(bridge.move_tilt, 0.0), "LEVEL")
        _verify_pose(level.sensors, 0, level.sensors.z_mm, level.sensors.rotation_deg)
        _check_rpc(await asyncio.to_thread(bridge.move_rotate, 0.0), "PARK_ROTATE")
        parked = _check_rpc(await asyncio.to_thread(bridge.move_z, 0.0), "PARK_Z")
        _verify_pose(parked.sensors, 0, 0)
    except BaseException:
        # Never continue a motion sequence from an unknown pose. Preserve the first failure.
        try:
            # Submit synchronously. A second cancellation during disconnect or
            # shutdown must not remove STOP from behind a pending serial RPC.
            stop = asyncio.get_running_loop().run_in_executor(None, bridge.stop)
            reply = await asyncio.shield(stop)
            if (reply.status, reply.state) != ("EMERGENCY_STOP", "FAULT"):
                raise SerialRpcError("Unexpected STOP acknowledgement.")
        except Exception:
            logging.getLogger(__name__).exception("STOP could not be confirmed")
        raise


async def _tilt_sweep(
    bridge: SerialHardwareBridge,
    angles: Sequence[float],
    z_park: float,
    tare: TiltTareMap | None = None,
) -> AsyncIterator[tuple[float, TiltMeasurement, SerialSensorSnapshot]]:
    _check_rpc(await asyncio.to_thread(bridge.move_z, z_park), "MOVE_Z_PARK")
    for deg in angles:
        _check_rpc(await asyncio.to_thread(bridge.move_tilt, deg), "MOVE_TILT")
        snap = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS").sensors
        _verify_pose(snap, deg, z_park)
        raw = np.asarray(snap.load_cells_g) * (GRAVITY_M_S2 / 1000)
        offset = np.zeros(3) if tare is None else tare[round(deg, 2)]
        # Net and tared increments can reveal overload, not the unknown absolute preload.
        if max(np.max(np.abs(raw)), np.max(np.abs(raw - offset))) > GRAVITY_M_S2:
            raise SerialRpcError("Load cell exceeds nominal 1 kg range.", status_code="OUT_OF_RANGE")
        yield deg, TiltMeasurement(snap.tilt_deg, raw - offset, raw, offset), snap
    level = _check_rpc(await asyncio.to_thread(bridge.move_tilt, 0.0), "LEVEL")
    _verify_pose(level.sensors, 0, z_park)


async def calibrate_empty_table_tilt_tare(
    bridge: SerialHardwareBridge,
    tilt_angles_deg: Sequence[float] = DEFAULT_TILT_ANGLES_DEG,
    z_home_offset_mm: float = 0.0,
    tilt_z_park_mm: float = 70.0,
) -> TiltTareMap:
    """Capture empty-table forces in N at each commanded tilt angle."""
    z_park = _park_height(z_home_offset_mm, tilt_z_park_mm)
    if len(set(tilt_angles_deg)) < 2 or not all(0 <= deg <= 40 for deg in tilt_angles_deg):
        raise ValueError("Invalid tilt calibration grid.")
    tare_map: TiltTareMap = {}
    async with _acquisition(bridge):
        _check_rpc(await asyncio.to_thread(bridge.tare), "TARE")
        async for deg, measurement, _ in _tilt_sweep(bridge, tilt_angles_deg, z_park):
            if deg == 0 and abs(np.sum(measurement.forces_N)) > 0.005 * GRAVITY_M_S2:
                raise SerialRpcError("Unexpected load after empty-table tare.", status_code="SENSOR_FAULT")
            tare_map[round(deg, 2)] = measurement.forces_N
    return tare_map


def _mag_grid(
    offset: float, heights: Sequence[float] = MAG_Z_HEIGHTS_M, angles: int = 12,
) -> list[tuple[float, float, float]]:
    """One serpentine grid for both empty-table and loaded scans."""
    if not len(heights) or angles < 1:
        raise ValueError("Empty magnetic calibration grid.")
    return [
        (round(z * 1000, 3), _z_command(offset, z * 1000), round(360 * k / angles, 3))
        for row, z in enumerate(heights)
        for k in (range(angles) if row % 2 == 0 else reversed(range(angles)))
    ]


async def _mag_sweep(
    bridge: SerialHardwareBridge, grid: list[tuple[float, float, float]],
) -> AsyncIterator[tuple[float, float, SerialSensorSnapshot]]:
    previous_z = None
    for z_mm, target, phi in grid:
        if target != previous_z:
            _check_rpc(await asyncio.to_thread(bridge.move_z, target), "MOVE_Z")
            previous_z = target
        _check_rpc(await asyncio.to_thread(bridge.move_rotate, phi), "MOVE_ROTATE")
        snap = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS").sensors
        _verify_pose(snap, 0, target, phi)
        if max(map(abs, snap.load_cells_g)) > 1000:
            raise SerialRpcError("Load cell exceeds nominal 1 kg range.", status_code="OUT_OF_RANGE")
        yield z_mm, phi, snap


async def calibrate_empty_table_magnetic_baseline(
    bridge: SerialHardwareBridge,
    z_heights_m: Sequence[float] = MAG_Z_HEIGHTS_M,
    num_angles: int = 12,
    z_home_offset_mm: float = 0.0,
    empty_mass_g: float = 0.0,
) -> MagneticBaselineMap:
    """Capture lab-frame background in tesla at the exact scan positions."""
    grid = _mag_grid(z_home_offset_mm, z_heights_m, num_angles)
    if not abs(empty_mass_g) <= 5.0:
        raise ValueError("Invalid empty-table tare.")
    baseline = {}
    async with _acquisition(bridge):
        async for z, phi, sample in _mag_sweep(bridge, grid):
            if abs(sum(sample.load_cells_g) - empty_mass_g) > 5.0:
                raise SerialRpcError("Load changed during empty-table calibration.", status_code="SENSOR_FAULT")
            baseline[(z, phi)] = np.asarray(sample.mag_uT) * 1e-6
    return baseline


async def run_serial_scan(
    bridge: SerialHardwareBridge,
    profile_id: ProfileId = "trick_cube",
    surface: SurfaceType = "acrylic",
    seed: int = 42,
    telemetry_callback: Optional[TelemetryCallback] = None,
    step_delay_s: float = 0.0,
    skip_tare: bool = True,
    flip_callback: Optional[FlipCallback] = None,
    magnetic_baseline_map: Optional[MagneticBaselineMap] = None,
    tilt_tare_map: Optional[TiltTareMap] = None,
    load_cell_z_offset_m: float = LOAD_CELL_Z_OFFSET_M,
    mag_sensor_azimuth_deg: float = 0.0,
    z_home_offset_mm: float = 0.0,
    tilt_z_park_mm: float = 70.0,
) -> DigitalTwinResult:
    """Run a calibrated scan. Geometry, camera and slide references remain synthetic."""
    source = "serial" if bridge.is_physical_serial else "loopback"
    hw = MockHardware(profile_id=profile_id, seed=seed)
    profile = hw.profile
    z_park = _park_height(z_home_offset_mm, tilt_z_park_mm)
    grid = _mag_grid(z_home_offset_mm)
    if not skip_tare or tilt_tare_map is None or magnetic_baseline_map is None:
        raise ValueError("Run empty-table Phase 0 before loading an object.")
    if not 0 <= load_cell_z_offset_m <= 0.15 or not math.isfinite(mag_sensor_azimuth_deg):
        raise ValueError("Invalid sensor geometry.")
    for vector in [tilt_tare_map.get(deg) for deg in DEFAULT_TILT_ANGLES_DEG] + [
        magnetic_baseline_map.get((z, phi)) for z, _, phi in grid
    ]:
        if np.shape(vector) != (3,) or not np.isfinite(vector).all():
            raise ValueError("Incomplete or invalid Phase 0 map.")

    async with _acquisition(bridge):
        tare_resp = _check_rpc(await asyncio.to_thread(bridge.read_sensors), "READ_SENSORS")
        try:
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
                    rotation_deg=0.0,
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
                    rotation_deg=0.0,
                    z_mm=0.0,
                    load_cells_g=list(tare_resp.sensors.load_cells_g),
                    mag_uT=list(tare_resp.sensors.mag_uT),
                    timestamp=time.time(),
                ),
                step_delay_s,
            )

        finally:
            # Use the same lighting state for loaded and empty magnetic scans.
            _check_rpc(await asyncio.to_thread(bridge.set_led, 0, False), "LED_OFF")

        upright_measurements = []
        async for target, measurement, snap in _tilt_sweep(bridge, DEFAULT_TILT_ANGLES_DEG, z_park, tilt_tare_map):
            upright_measurements.append(measurement)
            if np.sum(measurement.forces_N) <= 1e-6:
                raise SerialRpcError("Invalid or unloaded tilt sweep.", status_code="UNLOADED_TABLE")
            if target == 0:
                # The wire rounds each cell to 0.001 g. Keep the 50 and 1500 g endpoints inclusive.
                net_g = round(float(np.sum(measurement.forces_N)) * 1000 / GRAVITY_M_S2, 2)
                if not 50 <= net_g <= 1500:
                    raise SerialRpcError("Load outside 50–1500 g range.", status_code="OUT_OF_RANGE")
            await _emit(telemetry_callback, TelemetryFrame(
                phase="com_tilt_scan", progress=0.24 + 0.20 * len(upright_measurements) / len(DEFAULT_TILT_ANGLES_DEG),
                tilt_deg=snap.tilt_deg, rotation_deg=snap.rotation_deg, z_mm=snap.z_mm,
                load_cells_g=_forces_to_grams(measurement.forces_N), mag_uT=snap.mag_uT, timestamp=time.time(),
            ), step_delay_s)

        surface_friction = get_surface_friction_map(profile)

        def estimate(flipped):
            return compute_physics_com(
                upright_measurements=upright_measurements,
                flipped_measurements=flipped,
                object_height_m=geometry.dimensions_m[2],
                surface=surface,
                surface_friction=surface_friction,
                z_offset_m=load_cell_z_offset_m,
            )

        physics_com = estimate(None)
        planes = ConvexHull(geometry.vertices).equations
        if np.any(planes[:, :3] @ physics_com.com_m + planes[:, 3] > 1e-6):
            raise ValueError("Measured CoM lies outside the selected profile's convex hull.")

        # Sample in the upright frame *before* a human can invert the object.
        az = math.radians(mag_sensor_azimuth_deg)
        raw_mag_samples = []
        tare_g = tilt_tare_map[0.0] * (1000 / GRAVITY_M_S2)
        reference_g = float(np.sum(upright_measurements[0].forces_N)) * 1000 / GRAVITY_M_S2
        async for z_mm, phi, snap in _mag_sweep(bridge, grid):
            current_g = np.asarray(snap.load_cells_g) - tare_g
            if (np.max(np.abs(current_g)) > 1000
                    or abs(float(np.sum(current_g)) - reference_g) > 0.05 * reference_g):
                raise SerialRpcError("Load changed during magnetic sweep.", status_code="SENSOR_FAULT")
            rotation = rotation_z(-math.radians(snap.rotation_deg))
            sensor = np.array([MAG_SENSOR_RADIUS_M * math.cos(az), MAG_SENSOR_RADIUS_M * math.sin(az), z_mm / 1000])
            measured = np.asarray(snap.mag_uT) * 1e-6
            background = magnetic_baseline_map[(z_mm, phi)]
            delta = rotation @ (measured - background)
            raw_mag_samples.append(RawMagneticSample(
                phi_deg=phi, z_m=z_mm / 1000, pos_body_m=rotation @ sensor,
                b_meas_lab_T=measured, b_tare_lab_T=background, delta_b_body_T=delta,
            ))
            if len(raw_mag_samples) % 6 == 0:
                await _emit(telemetry_callback, TelemetryFrame(
                    phase="magnetic_xray", progress=0.44 + 0.26 * len(raw_mag_samples) / len(grid),
                    tilt_deg=snap.tilt_deg, rotation_deg=snap.rotation_deg, z_mm=snap.z_mm,
                    load_cells_g=snap.load_cells_g, mag_uT=(delta * 1e6).tolist(), timestamp=time.time(),
                ), step_delay_s)

        flipped_measurements = None
        if flip_callback is not None:
            _check_rpc(await asyncio.to_thread(bridge.move_rotate, 0.0), "PARK_ROTATE")
            _check_rpc(await asyncio.to_thread(bridge.move_z, z_park), "MOVE_Z_PARK")
            if await flip_callback():
                flipped_measurements = [
                    reading async for _, reading, _ in _tilt_sweep(bridge, DEFAULT_TILT_ANGLES_DEG, z_park, tilt_tare_map)
                ]

    if flipped_measurements is not None:
        physics_com = estimate(flipped_measurements)
    await _emit(telemetry_callback, TelemetryFrame(
        phase="flip_and_stitch" if flipped_measurements else "com_estimate", progress=0.74,
        tilt_deg=0, rotation_deg=0, z_mm=0, load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
        mag_uT=tare_resp.sensors.mag_uT, timestamp=time.time(),
    ), step_delay_s)

    # Phase 4b: 120 fps OpenCV Optical Flow Slide & Tip-Over Analysis (0.80)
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
            progress=0.80,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

    # Phase 4c: MuJoCo Closed-Loop Sim2Real Friction Calibration (0.86)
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
            progress=0.86,
            tilt_deg=0.0,
            rotation_deg=0.0,
            z_mm=0.0,
            load_cells_g=_forces_to_grams(upright_measurements[0].forces_N),
            mag_uT=list(tare_resp.sensors.mag_uT),
            timestamp=time.time(),
        ),
        step_delay_s,
    )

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
        "source": source,
        "synthetic_inputs": ["geometry", "surface_friction", "camera", "slide_curve"],
        "slipped": sim2real.slipped,
        "flip_passed": physics_com.passed_validation,
        "profile_id": profile.id,
        "name": profile.name,
        "surface": surface,
        "mass_kg": physics_com.mass_kg,
        "com_m": physics_com.com_m,
        "dimensions_m": geometry.dimensions_m,
        "dipole_pos_m": magnetic_xray.dipole.position_m if magnetic_xray.dipole else None,
        "dipole_r2": magnetic_xray.dipole.r2 if magnetic_xray.dipole else 0.0,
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
        source=source,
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
