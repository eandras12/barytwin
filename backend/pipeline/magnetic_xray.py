"""Cylindrical magnetic anomaly heatmap and SciPy nonlinear dipole localization.

All internal optimization runs in strict SI units (meters, Tesla, A*m^2) using
`scipy.optimize.least_squares(method='trf', x_scale='jac')` with singularity-safe
bounds (`|x0|, |y0| <= 0.85 * R_s`, `z0 in [0, max_z]`).
"""

from __future__ import annotations

from typing import List, Optional, Sequence

import numpy as np
from scipy.optimize import least_squares

from backend.hardware.mock_hardware import (
    MU0_OVER_4PI,
    RawMagneticSample,
    dipole_field_T,
)
from backend.models import DipoleEstimate, MagneticSample, MagneticXrayResult

# Match the inspector's minimum fit quality. A heatmap may be useful even
# when one dipole does not explain the field well enough to report a location.
MIN_DIPOLE_R2 = 0.85


def _linear_moment_estimate(
    positions_m: np.ndarray,
    b_obs_T: np.ndarray,
    dipole_pos_m: np.ndarray,
) -> np.ndarray:
    """Solve linear least-squares for dipole moment `m` given fixed position `p0`."""
    n = positions_m.shape[0]
    r = positions_m - dipole_pos_m[None, :]
    r_norm = np.maximum(np.linalg.norm(r, axis=1), 1e-6)

    design = np.zeros((3 * n, 3), dtype=float)
    eye3 = np.eye(3, dtype=float)
    for i in range(n):
        ri = r[i]
        rn = r_norm[i]
        block = MU0_OVER_4PI * (3.0 * np.outer(ri, ri) / (rn**5) - eye3 / (rn**3))
        design[3 * i : 3 * i + 3, :] = block

    m_est, _, _, _ = np.linalg.lstsq(design, b_obs_T.reshape(-1), rcond=None)
    return np.clip(m_est, -0.95, 0.95)


def localize_magnetic_dipole(
    raw_samples: List[RawMagneticSample],
    sensor_radius_m: float,
    true_dipole_pos_m: Optional[Sequence[float]] = None,
) -> MagneticXrayResult:
    """Build cylindrical magnetic heatmap and fit single 3D magnetic dipole."""
    if not np.isfinite(sensor_radius_m) or sensor_radius_m <= 0.0:
        raise ValueError("Expected a finite positive sensor radius.")
    if len(raw_samples) < 4:
        raise ValueError("A cylindrical scan needs at least four distinct positions.")

    positions_m = np.array([s.pos_body_m for s in raw_samples], dtype=float)
    b_obs_T = np.array([s.delta_b_body_T for s in raw_samples], dtype=float)
    if (
        positions_m.shape != (len(raw_samples), 3)
        or b_obs_T.shape != positions_m.shape
        or not np.isfinite(positions_m).all()
        or not np.isfinite(b_obs_T).all()
        or not all(np.isfinite(s.phi_deg) and np.isfinite(s.z_m) for s in raw_samples)
    ):
        raise ValueError("Expected finite 3D magnetic samples.")
    if not np.allclose(np.linalg.norm(positions_m[:, :2], axis=1), sensor_radius_m, atol=1e-6):
        raise ValueError("Sensor positions do not match the scan radius.")
    if np.linalg.matrix_rank(positions_m - positions_m[0], tol=1e-7) < 3:
        raise ValueError("A cylindrical scan needs distinct azimuths and heights.")
    b_mag_T = np.linalg.norm(b_obs_T, axis=1)

    api_samples: List[MagneticSample] = []
    for sample, mag_T in zip(raw_samples, b_mag_T):
        delta_uT = np.asarray(sample.delta_b_body_T) * 1e6
        api_samples.append(
            MagneticSample(
                phi_deg=sample.phi_deg,
                z_m=sample.z_m,
                pos_m=[round(float(v), 6) for v in sample.pos_body_m],
                delta_b_uT=[round(float(v), 4) for v in delta_uT],
                magnitude_uT=round(float(mag_T * 1e6), 4),
            )
        )

    def result(dipole: Optional[DipoleEstimate]) -> MagneticXrayResult:
        return MagneticXrayResult(
            sensor_radius_m=round(sensor_radius_m, 6),
            samples=api_samples,
            dipole=dipole,
            max_anomaly_uT=round(float(b_mag_T.max() * 1e6), 4),
        )

    ss_tot = float(np.sum((b_obs_T - np.mean(b_obs_T, axis=0, keepdims=True)) ** 2))
    if ss_tot <= 1e-30 or float(b_mag_T.max()) < 1e-10:
        # R² is undefined for a constant field. Never report a fitted location
        # for a signal below the 0.0001 µT resolution of the returned samples.
        return result(None)

    # Singularity-safe bounds strictly inside the cylindrical sensor trajectory:
    # inscribed square half-side (0.85 / sqrt(2)) guarantees r_xy <= 0.85 * R_s even at corners.
    xy_bound = (0.85 / np.sqrt(2.0)) * sensor_radius_m
    z_max = max(float(positions_m[:, 2].max()), 0.10)
    lb = np.array([-xy_bound, -xy_bound, 0.0, -1.0, -1.0, -1.0], dtype=float)
    ub = np.array([xy_bound, xy_bound, z_max, 1.0, 1.0, 1.0], dtype=float)

    def residuals(params: np.ndarray) -> np.ndarray:
        p0 = params[:3]
        moment = params[3:]
        b_pred = dipole_field_T(positions_m, p0, moment)
        return (b_pred - b_obs_T).reshape(-1)

    # Primary initialization from max |delta_B| hotspot, pulled radially inward
    k_max = int(np.argmax(b_mag_T))
    hotspot_pos = positions_m[k_max]
    p_init_hotspot = np.array(
        [
            np.clip(0.40 * hotspot_pos[0], -xy_bound * 0.9, xy_bound * 0.9),
            np.clip(0.40 * hotspot_pos[1], -xy_bound * 0.9, xy_bound * 0.9),
            np.clip(hotspot_pos[2], 0.005, z_max - 0.005),
        ],
        dtype=float,
    )
    m_init_hotspot = _linear_moment_estimate(positions_m, b_obs_T, p_init_hotspot)
    x0_primary = np.concatenate([p_init_hotspot, m_init_hotspot])

    best_sol = least_squares(
        residuals,
        x0_primary,
        bounds=(lb, ub),
        method="trf",
        x_scale="jac",
        ftol=1e-12,
        xtol=1e-12,
        gtol=1e-12,
    )

    # Fallback multi-start from cylinder center if primary fit is suboptimal
    b_pred_primary = dipole_field_T(positions_m, best_sol.x[:3], best_sol.x[3:])
    ss_res_primary = float(np.sum((b_obs_T - b_pred_primary) ** 2))
    r2_primary = 1.0 - ss_res_primary / ss_tot

    if not best_sol.success or r2_primary < 0.95:
        p_init_center = np.array([0.0, 0.0, 0.5 * z_max], dtype=float)
        m_init_center = _linear_moment_estimate(positions_m, b_obs_T, p_init_center)
        x0_center = np.concatenate([p_init_center, m_init_center])
        alt_sol = least_squares(
            residuals,
            x0_center,
            bounds=(lb, ub),
            method="trf",
            x_scale="jac",
            ftol=1e-12,
            xtol=1e-12,
            gtol=1e-12,
        )
        if alt_sol.success and (not best_sol.success or alt_sol.cost < best_sol.cost):
            best_sol = alt_sol

    if not best_sol.success or not np.isfinite(best_sol.x).all():
        raise RuntimeError("Magnetic dipole optimization did not converge.")

    pos_est = best_sol.x[:3]
    moment_est = best_sol.x[3:]
    b_pred = dipole_field_T(positions_m, pos_est, moment_est)

    ss_res = float(np.sum((b_obs_T - b_pred) ** 2))
    r2 = 1.0 - ss_res / ss_tot
    if not np.isfinite(r2) or r2 < MIN_DIPOLE_R2:
        return result(None)
    rmse_uT = float(np.sqrt(np.mean((b_obs_T - b_pred) ** 2)) * 1e6)

    pos_err_mm: Optional[float] = None
    if true_dipole_pos_m is not None:
        true_arr = np.array(true_dipole_pos_m, dtype=float)
        pos_err_mm = round(float(np.linalg.norm(pos_est - true_arr) * 1000.0), 4)

    dipole = DipoleEstimate(
        position_m=[round(float(v), 6) for v in pos_est],
        moment_Am2=[round(float(v), 6) for v in moment_est],
        r2=round(r2, 6),
        rmse_uT=round(rmse_uT, 4),
        position_error_mm=pos_err_mm,
    )

    return result(dipole)
