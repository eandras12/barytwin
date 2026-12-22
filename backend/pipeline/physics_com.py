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

    if not math.isfinite(z_offset_m) or z_offset_m < 0:
        raise ValueError("Invalid load cell offset.")
    cell_xy = load_cell_positions_xy()
    mass_estimates: List[float] = []
    y_estimates: List[float] = []
    tan_thetas: List[float] = []
    x_projs: List[float] = []

    for meas in measurements:
        if (not -1 <= meas.tilt_deg <= INCLINE_CEILING_DEG + 1
                or np.shape(meas.forces_N) != (3,) or not np.isfinite(meas.forces_N).all()):
            raise ValueError("Invalid tilt angle or force vector.")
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

    # Duplicate poses cannot constrain height. Reject a moving load as well.
    if np.ptp(t_arr) < math.tan(math.radians(1.0)):
        raise ValueError("Insufficient tilt span for height regression.")
    if np.ptp(mass_estimates) > 0.05 * np.mean(mass_estimates) or np.ptp(y_estimates) > 0.002:
        raise ValueError("Inconsistent mass or transverse displacement during tilt sweep.")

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
        raise ValueError("Constant projected center of mass cannot resolve height.")

    return mass_kg, np.array([x_cm, y_cm, z_cm], dtype=float), r2


def compute_physics_com(
    upright_measurements: List[TiltMeasurement],
    flipped_measurements: List[TiltMeasurement] | None,
    object_height_m: float,
    surface: SurfaceType,
    surface_friction: Dict[SurfaceType, FrictionPair],
    z_offset_m: float = LOAD_CELL_Z_OFFSET_M,
) -> PhysicsComResult:
    """Compute 3D CoM, Flip-and-Stitch cross-validation, and active surface friction."""
    mass_kg, com_upright, r2 = estimate_single_pose_com(
        upright_measurements, z_offset_m=z_offset_m
    )
    if not math.isfinite(object_height_m) or object_height_m <= 0:
        raise ValueError("Invalid object height.")
    if not 0 <= com_upright[2] <= object_height_m or r2 < 0.98:
        raise ValueError("CoM outside profile height or poor tilt regression.")

    flipped_result = None
    cross_val_error_mm = None
    passed_validation = False
    if flipped_measurements is not None:
        flip_mass, flip_com, flip_r2 = estimate_single_pose_com(
            flipped_measurements, z_offset_m=z_offset_m
        )
        mapped = np.array([flip_com[0], -flip_com[1], object_height_m - flip_com[2]])
        flipped_result = [round(float(v), 6) for v in mapped]
        error = float(np.linalg.norm(com_upright - mapped) * 1000.0)
        cross_val_error_mm = round(error, 4)
        passed_validation = (
            error < CROSS_VALIDATION_THRESHOLD_MM
            and math.isclose(mass_kg, flip_mass, rel_tol=0.02)
            and 0 <= flip_com[2] <= object_height_m
            and flip_r2 >= 0.98
        )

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
        com_flipped_m=flipped_result,
        cross_validation_error_mm=cross_val_error_mm,
        passed_validation=passed_validation,
        tilt_regression_r2=round(r2, 6),
        surface_friction=surface_friction,
        active_friction=active_friction,
    )
