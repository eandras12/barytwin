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

    lx = max(float(dimensions_m[0]), 0.02)
    ly = max(float(dimensions_m[1]), 0.02)
    lz = max(float(dimensions_m[2]), 0.02)
    hx, hy, hz = lx * 0.5, ly * 0.5, lz * 0.5
    mass = max(float(mass_kg), 0.01)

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
      <geom name="slider_geom" type="box" size="{hx:.6f} {hy:.6f} {hz:.6f}" mass="{mass:.6f}"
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
        sim_x_mm[step_idx] = max(0.0, float(data.qpos[0]) * 1000.0)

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
    """Calibrate MuJoCo kinetic friction `mu_k` against a measured incline slide curve."""
    times_s = np.array([pt[0] for pt in measured_curve], dtype=float)
    meas_mm = np.array([pt[1] for pt in measured_curve], dtype=float)

    if not slipped or len(times_s) < 2 or float(meas_mm.max()) < 0.5:
        zero_sim = np.zeros_like(meas_mm)
        no_slip_rmse = float(np.sqrt(np.mean((zero_sim - meas_mm) ** 2))) if len(meas_mm) else 0.0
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
    mu_upper = min(1.20, max(0.025, math.tan(theta) * 0.999))
    mu_lower = min(0.01, mu_upper * 0.25)
    opt = minimize_scalar(
        _objective,
        bounds=(mu_lower, mu_upper),
        method="bounded",
        options={"xatol": 1e-4, "maxiter": 40},
    )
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

    return Sim2RealCalibrationData(
        engine="mujoco",
        mujoco_version=mujoco.__version__,
        surface=surface,
        test_angle_deg=round(float(test_angle_deg), 2),
        slipped=True,
        mu_k_measured_est=round(float(mu_k_initial), 4),
        mu_k_calibrated=round(mu_k_calibrated, 4),
        rmse_mm=round(rmse_mm, 4),
        measured_curve=_downsample_curve(times_s, meas_mm),
        simulated_curve=_downsample_curve(times_s, sim_best_mm),
    )
