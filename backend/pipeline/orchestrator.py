"""End-to-end multi-phase mock scan orchestrator with async telemetry emission."""

from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable, Optional

from backend.hardware.camera_client import SyntheticSlideCameraClient
from backend.hardware.mock_hardware import (
    GRAVITY_M_S2,
    MAG_SENSOR_RADIUS_M,
    MockHardware,
    get_surface_friction_map,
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
