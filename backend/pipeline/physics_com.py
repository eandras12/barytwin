"""3D Center of Mass (CoM) estimation, Flip-and-Stitch validation, and friction analysis.

Uses 3x HX711 load-cell normal forces across tilt angles with exact cos(theta)
normal-force equilibrium:
    sum(F_n,i) = M * g * cos(theta)
    x_proj(theta) = x_cm + (z_cm + z_offset) * tan(theta)
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

import numpy as np

from backend.hardware.mock_hardware import (
    GRAVITY_M_S2,
    LOAD_CELL_Z_OFFSET_M,
    TiltMeasurement,
    load_cell_positions_xy,
)
from backend.models import ActiveFriction, FrictionPair, PhysicsComResult, SurfaceType

CROSS_VALIDATION_THRESHOLD_MM = 2.0
INCLINE_CEILING_DEG = 40.0


def estimate_single_pose_com(
    measurements: List[TiltMeasurement],
    z_offset_m: float = LOAD_CELL_Z_OFFSET_M,
) -> Tuple[float, np.ndarray, float]:
    """Estimate (mass_kg, com_m, tilt_regression_r2) from a tilt sweep.

    Args:
        measurements: List of tared load-cell readings across tilt angles (at least 2 angles).
        z_offset_m: Vertical distance from table top (z=0) to load-cell plane [m].

    Returns:
        Tuple of (mass_kg, com_m ndarray(3,), tilt_regression_r2).
    """
    if len(measurements) < 2:
        raise ValueError("At least 2 tilt angles are required for 3D CoM regression.")

    cell_xy = load_cell_positions_xy()
    mass_estimates: List[float] = []
    y_estimates: List[float] = []
    tan_thetas: List[float] = []
    x_projs: List[float] = []

    for meas in measurements:
        theta_rad = math.radians(meas.tilt_deg)
        cos_t = math.cos(theta_rad)
        tan_t = math.tan(theta_rad)

        total_fn = float(np.sum(meas.forces_N))
        if total_fn <= 1e-9:
            raise ValueError(f"Non-positive total normal force at tilt {meas.tilt_deg} deg.")

        # Exact cos(theta)-aware normal force equilibrium: sum(F_n) = M * g * cos(theta)
        mass_estimates.append(total_fn / (GRAVITY_M_S2 * cos_t))

        x_proj = float(np.dot(cell_xy[:, 0], meas.forces_N) / total_fn)
        y_proj = float(np.dot(cell_xy[:, 1], meas.forces_N) / total_fn)

        x_projs.append(x_proj)
        y_estimates.append(y_proj)
        tan_thetas.append(tan_t)

    t_arr = np.array(tan_thetas, dtype=float)
    x_arr = np.array(x_projs, dtype=float)

    # Ordinary least squares: x_proj = x_cm + (z_cm + z_offset) * tan(theta)
    design = np.column_stack([np.ones_like(t_arr), t_arr])
    coeffs, _, _, _ = np.linalg.lstsq(design, x_arr, rcond=None)
    x_cm = float(coeffs[0])
    slope = float(coeffs[1])
    z_cm = slope - z_offset_m
    y_cm = float(np.mean(y_estimates))
    mass_kg = float(np.mean(mass_estimates))

    # Coefficient of determination R^2 for the tilt regression
    x_pred = design @ coeffs
    ss_res = float(np.sum((x_arr - x_pred) ** 2))
    ss_tot = float(np.sum((x_arr - np.mean(x_arr)) ** 2))
    if ss_tot > 1e-18:
        r2 = max(0.0, min(1.0, 1.0 - ss_res / ss_tot))
    else:
        r2 = 1.0

    return mass_kg, np.array([x_cm, y_cm, z_cm], dtype=float), r2


def compute_physics_com(
    upright_measurements: List[TiltMeasurement],
    flipped_measurements: List[TiltMeasurement],
    object_height_m: float,
    surface: SurfaceType,
    surface_friction: Dict[SurfaceType, FrictionPair],
    z_offset_m: float = LOAD_CELL_Z_OFFSET_M,
) -> PhysicsComResult:
    """Compute 3D CoM, Flip-and-Stitch cross-validation, and active surface friction."""
    mass_kg, com_upright, r2 = estimate_single_pose_com(
        upright_measurements, z_offset_m=z_offset_m
    )
    _, com_flipped_raw, _ = estimate_single_pose_com(
        flipped_measurements, z_offset_m=z_offset_m
    )

    # Map 180 deg X-flipped CoM back into the upright object coordinate frame
    com_flipped_mapped = np.array(
        [
            com_flipped_raw[0],
            -com_flipped_raw[1],
            object_height_m - com_flipped_raw[2],
        ],
        dtype=float,
    )

    cross_val_error_mm = float(np.linalg.norm(com_upright - com_flipped_mapped) * 1000.0)
    passed_validation = cross_val_error_mm < CROSS_VALIDATION_THRESHOLD_MM

    pair = surface_friction[surface]
    critical_angle_deg = math.degrees(math.atan(pair.mu_s))
    active_friction = ActiveFriction(
        surface=surface,
        mu_s=pair.mu_s,
        mu_k=pair.mu_k,
        critical_angle_deg=round(critical_angle_deg, 3),
        exceeds_40deg_ceiling=critical_angle_deg > INCLINE_CEILING_DEG,
    )

    return PhysicsComResult(
        mass_kg=round(mass_kg, 6),
        com_m=[round(float(v), 6) for v in com_upright],
        com_flipped_m=[round(float(v), 6) for v in com_flipped_mapped],
        cross_validation_error_mm=round(cross_val_error_mm, 4),
        passed_validation=passed_validation,
        tilt_regression_r2=round(r2, 6),
        surface_friction=surface_friction,
        active_friction=active_friction,
    )
