"""Closed-loop Sim2Real friction calibration using native macOS MuJoCo.

Constructs an in-memory MuJoCo rigid-body incline sliding scene (flat ground plane
with tilted gravity vector g = [g*sin(theta), 0, -g*cos(theta)], mathematically
equivalent to an inclined plane at angle `theta`) and optimizes the simulator's
sliding friction parameter `mu_k` via `scipy.optimize.minimize_scalar` to minimize
RMSE against the measured 120 fps slide displacement curve.
"""

from __future__ import annotations

import math
from typing import List, Sequence, Tuple

import mujoco
import numpy as np
from scipy.optimize import minimize_scalar

from backend.hardware.mock_hardware import GRAVITY_M_S2
from backend.models import Sim2RealCalibrationData, Sim2RealCurvePoint, SurfaceType

SIM_TIMESTEP_S = 0.002
DISPLAY_CURVE_POINTS = 25
MAX_FIT_RMSE_MM = 5.0  # Spiral 2 AC-3


def _build_incline_mjcf_xml(
    mass_kg: float,
    dimensions_m: Sequence[float],
    test_angle_deg: float,
    mu_k_init: float,
) -> str:
    """Build a minimal in-memory MuJoCo XML scene for pure 1D incline sliding."""
    theta = math.radians(test_angle_deg)
    gx = GRAVITY_M_S2 * math.sin(theta)
    gz = -GRAVITY_M_S2 * math.cos(theta)

    lx, ly, lz = dimensions_m
    hx, hy, hz = lx * 0.5, ly * 0.5, lz * 0.5

    # Floor friction is set near zero so effective contact friction max(floor, box) == box mu_k.
    # solref timeconst=0.005 (>= 2.5 * timestep) + elliptic cone avoids pyramidal contact stiffness jitter.
    return f"""<mujoco model="barytwin_sim2real_incline">
  <compiler angle="radian"/>
  <option timestep="{SIM_TIMESTEP_S}" gravity="{gx:.8f} 0 {gz:.8f}" integrator="implicitfast" cone="elliptic"/>
  <worldbody>
    <geom name="incline_plane" type="plane" size="5 5 0.01" condim="3"
          friction="0.0001 0.0001 0.0001" solref="0.005 1" solimp="0.95 0.99 0.0005"/>
    <body name="slider" pos="0 0 {hz:.6f}">
      <joint name="slide_x" type="slide" axis="1 0 0" damping="0"/>
      <joint name="slide_z" type="slide" axis="0 0 1" damping="0"/>
      <geom name="slider_geom" type="box" size="{hx:.6f} {hy:.6f} {hz:.6f}" mass="{mass_kg:.6f}"
            condim="3" friction="{mu_k_init:.6f} 0.005 0.0001"
            solref="0.005 1" solimp="0.95 0.99 0.0005"/>
    </body>
  </worldbody>
</mujoco>
"""


def _simulate_slide_curve_mm(
    model: mujoco.MjModel,
    data: mujoco.MjData,
    slider_geom_id: int,
    mu_k: float,
    times_s: np.ndarray,
    gx: float,
    gz: float,
) -> np.ndarray:
    """Simulate displacement s(t) in millimeters at `times_s` for a given `mu_k`."""
    model.geom_friction[slider_geom_id, 0] = float(mu_k)
    mujoco.mj_resetData(model, data)

    # Brief vertical settle on the contact plane with zero lateral gravity
    model.opt.gravity[0] = 0.0
    model.opt.gravity[1] = 0.0
    model.opt.gravity[2] = gz
    for _ in range(10):
        mujoco.mj_step(model, data)

    # Reset x displacement & velocity, enable down-slope gravity
    data.qpos[0] = 0.0
    data.qvel[0] = 0.0
    data.qvel[1] = 0.0
    data.time = 0.0
    model.opt.gravity[0] = gx
    model.opt.gravity[2] = gz

    duration_s = float(times_s[-1])
    n_steps = int(math.ceil(duration_s / model.opt.timestep)) + 2
    sim_t = np.empty(n_steps + 1, dtype=float)
    sim_x_mm = np.empty(n_steps + 1, dtype=float)
    sim_t[0] = 0.0
    sim_x_mm[0] = 0.0

    for step_idx in range(1, n_steps + 1):
        mujoco.mj_step(model, data)
        sim_t[step_idx] = float(data.time)
        sim_x_mm[step_idx] = float(data.qpos[0]) * 1000.0

    if not np.all(np.isfinite(sim_x_mm)) or not np.all(np.diff(sim_t) > 0):
        raise RuntimeError("Invalid MuJoCo slide trajectory.")
    return np.interp(times_s, sim_t, sim_x_mm)


def _downsample_curve(
    times_s: np.ndarray,
    displacements_mm: np.ndarray,
    max_points: int = DISPLAY_CURVE_POINTS,
) -> List[Sim2RealCurvePoint]:
    n = len(times_s)
    if n <= max_points:
        indices = np.arange(n, dtype=int)
    else:
        indices = np.unique(np.round(np.linspace(0, n - 1, max_points)).astype(int))
    return [
        Sim2RealCurvePoint(
            t_s=round(float(times_s[i]), 4),
            displacement_mm=round(float(displacements_mm[i]), 3),
        )
        for i in indices
    ]


def calibrate_sim2real_mujoco(
    mass_kg: float,
    dimensions_m: Sequence[float],
    surface: SurfaceType,
    test_angle_deg: float,
    slipped: bool,
    measured_curve: Sequence[Tuple[float, float]],
    mu_k_initial: float,
) -> Sim2RealCalibrationData:
    """Fit kinetic friction on an ideal, unbounded incline, starting from rest.

    On a stationary trace, slipped=False denotes no fit. Both friction fields
    retain the input prior and RMSE describes just the zero-motion reference.
    """
    dims = np.asarray(dimensions_m, dtype=float)
    if (
        dims.shape != (3,) or not np.isfinite(dims).all() or np.any(dims <= 0.0)
        or not math.isfinite(mass_kg) or mass_kg <= 0.0
        or not math.isfinite(mu_k_initial) or mu_k_initial < 0.0
        or not 0.0 <= test_angle_deg <= 40.0
    ):
        raise ValueError("Invalid dimensions, mass, prior friction or tilt angle.")
    curve = np.asarray(measured_curve, dtype=float)
    if curve.ndim != 2 or curve.shape[1] != 2 or len(curve) < 3 or not np.isfinite(curve).all():
        raise ValueError("Expected at least three finite (time, displacement) samples.")
    times_s, meas_mm = curve.T
    if times_s[0] != 0.0 or np.any(np.diff(times_s) <= 0.0):
        raise ValueError("Slide sample times must start at zero and strictly increase.")
    if abs(meas_mm[0]) >= 0.5 or np.any(meas_mm < -0.5):
        raise ValueError("Expected downslope displacement relative to the starting position.")
    if not slipped:
        if np.max(np.abs(meas_mm)) >= 0.5:
            raise ValueError("No-slip flag contradicts the supplied displacement.")
        zero_sim = np.zeros_like(meas_mm)
        no_slip_rmse = float(np.sqrt(np.mean(meas_mm ** 2)))
        return Sim2RealCalibrationData(
            engine="mujoco",
            mujoco_version=mujoco.__version__,
            surface=surface,
            test_angle_deg=round(float(test_angle_deg), 2),
            slipped=False,
            mu_k_measured_est=round(float(mu_k_initial), 4),
            mu_k_calibrated=round(float(mu_k_initial), 4),
            rmse_mm=round(no_slip_rmse, 4),
            measured_curve=_downsample_curve(times_s, meas_mm),
            simulated_curve=_downsample_curve(times_s, zero_sim),
        )

    theta = math.radians(test_angle_deg)
    gx = GRAVITY_M_S2 * math.sin(theta)
    gz = -GRAVITY_M_S2 * math.cos(theta)
    if meas_mm[-1] < 0.5 or gx <= 0.0:
        raise ValueError("Insufficient downslope motion for kinetic friction fitting.")

    # Independent estimate from s(t) = a t² / 2. Passing through the profile's
    # prior here would make agreement with the synthetic truth tautological.
    basis = 0.5 * times_s**2
    accel = float(np.dot(basis, meas_mm * 0.001) / np.dot(basis, basis))
    mu_k_estimate = (gx - accel) / -gz
    if not math.isfinite(mu_k_estimate) or mu_k_estimate < 0.0 or accel <= 0.0:
        raise ValueError("Slide acceleration is inconsistent with passive friction.")

    xml = _build_incline_mjcf_xml(
        mass_kg=mass_kg,
        dimensions_m=dimensions_m,
        test_angle_deg=test_angle_deg,
        mu_k_init=mu_k_initial,
    )
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    slider_geom_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "slider_geom")

    def _objective(mu_candidate: float) -> float:
        sim_mm = _simulate_slide_curve_mm(
            model=model,
            data=data,
            slider_geom_id=slider_geom_id,
            mu_k=mu_candidate,
            times_s=times_s,
            gx=gx,
            gz=gz,
        )
        diff = sim_mm - meas_mm
        return float(np.sqrt(np.mean(diff * diff)))

    # Strictly bound upper mu_k below tan(theta) so optimizer never enters the flat no-slip plateau.
    mu_upper = math.tan(theta) * 0.999
    mu_lower = 0.0001  # floor friction
    if mu_upper <= mu_lower:
        raise ValueError("Incline too shallow for the contact model.")
    opt = minimize_scalar(
        _objective,
        bounds=(mu_lower, mu_upper),
        method="bounded",
        options={"xatol": 1e-4, "maxiter": 40},
    )
    if not opt.success or not math.isfinite(opt.x) or not math.isfinite(opt.fun):
        raise RuntimeError("MuJoCo friction optimization did not converge.")
    mu_k_calibrated = float(opt.x)
    sim_best_mm = _simulate_slide_curve_mm(
        model=model,
        data=data,
        slider_geom_id=slider_geom_id,
        mu_k=mu_k_calibrated,
        times_s=times_s,
        gx=gx,
        gz=gz,
    )
    rmse_mm = float(np.sqrt(np.mean((sim_best_mm - meas_mm) ** 2)))
    if not math.isfinite(rmse_mm) or rmse_mm >= MAX_FIT_RMSE_MM:
        raise ValueError("Slide trace is inconsistent with the fitted MuJoCo model.")

    return Sim2RealCalibrationData(
        engine="mujoco",
        mujoco_version=mujoco.__version__,
        surface=surface,
        test_angle_deg=round(float(test_angle_deg), 2),
        slipped=True,
        mu_k_measured_est=round(mu_k_estimate, 4),
        mu_k_calibrated=round(mu_k_calibrated, 4),
        rmse_mm=round(rmse_mm, 4),
        measured_curve=_downsample_curve(times_s, meas_mm),
        simulated_curve=_downsample_curve(times_s, sim_best_mm),
    )
