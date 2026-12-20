"""Deterministic seeded mock hardware for TwinForge 3D Vertical Slice 1.

Simulates:
- Two physical calibration profiles:
  1. `trick_cube`: 60x60x60 mm cube with off-center hidden steel bolt.
  2. `gaming_mouse`: 122x66x40 mm sculpted ergonomic mouse shell with rear battery/sensor.
- 3x HX711 load cells at 120 deg on radius R = 0.075 m with z_offset = 0.012 m,
  including exact cos(theta) normal force scaling, angle-dependent empty-table tare,
  and realistic Gaussian sensor noise.
- Flip-and-Stitch 180 deg X-axis flipped load-cell dataset.
- Cylindrical MMC5983MA magnetic scan (24 angles x 6 Z heights = 144 samples)
  at sensor_radius_m = 0.095 m, simulating lab-frame background + remanent dipole,
  tare subtraction, and R_z(-phi) rotation into body frame.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, List, Tuple

import numpy as np

from backend.models import FrictionPair, GeometryData, ProfileId, ProfileInfo, SurfaceType

GRAVITY_M_S2 = 9.80665
MU0_OVER_4PI = 1e-7  # T * m / A

LOAD_CELL_RADIUS_M = 0.075
LOAD_CELL_Z_OFFSET_M = 0.012
LOAD_CELL_ANGLES_DEG = (0.0, 120.0, 240.0)
DEFAULT_TILT_ANGLES_DEG = (0.0, 8.0, 16.0, 24.0, 32.0)

MAG_SENSOR_RADIUS_M = 0.095
MAG_NUM_ANGLES = 24
MAG_Z_HEIGHTS_M = (0.005, 0.017, 0.029, 0.041, 0.053, 0.065)


@dataclass(frozen=True)
class ObjectProfile:
    id: ProfileId
    name: str
    description: str
    kind: str  # "box" or "mesh"
    dimensions_m: Tuple[float, float, float]
    mass_kg: float
    true_com_m: Tuple[float, float, float]
    true_dipole_pos_m: Tuple[float, float, float]
    true_dipole_moment_Am2: Tuple[float, float, float]
    friction: Dict[SurfaceType, Tuple[float, float]]


PROFILES: Dict[ProfileId, ObjectProfile] = {
    "trick_cube": ObjectProfile(
        id="trick_cube",
        name="Trick Cube (Hidden Steel Bolt)",
        description="60x60x60 mm PLA calibration cube containing an off-center hidden steel bolt.",
        kind="box",
        dimensions_m=(0.060, 0.060, 0.060),
        mass_kg=0.245,
        true_com_m=(0.012, 0.008, 0.039),
        true_dipole_pos_m=(0.018, 0.014, 0.044),
        true_dipole_moment_Am2=(0.004, -0.002, 0.018),
        friction={
            "acrylic": (0.28, 0.22),
            "silicone": (0.72, 0.61),
            "fabric": (0.48, 0.40),
        },
    ),
    "gaming_mouse": ObjectProfile(
        id="gaming_mouse",
        name="Ergonomic Gaming Mouse",
        description="122x66x40 mm sculpted ergonomic mouse shell with rear battery and optical sensor.",
        kind="mesh",
        dimensions_m=(0.122, 0.066, 0.040),
        mass_kg=0.098,
        true_com_m=(-0.011, 0.002, 0.017),
        true_dipole_pos_m=(-0.022, 0.000, 0.015),
        true_dipole_moment_Am2=(-0.003, 0.005, 0.011),
        friction={
            "acrylic": (0.14, 0.10),
            "silicone": (0.58, 0.49),
            "fabric": (0.24, 0.19),
        },
    ),
    "l_bracket": ObjectProfile(
        id="l_bracket",
        name="CNC L-Bracket (Concave + Hidden Steel Dowel)",
        description="90x60x72 mm non-convex CNC L-bracket containing an off-center hidden steel dowel.",
        kind="mesh",
        dimensions_m=(0.090, 0.060, 0.072),
        mass_kg=0.310,
        true_com_m=(-0.014, 0.002, 0.027),
        true_dipole_pos_m=(-0.031, 0.004, 0.048),
        true_dipole_moment_Am2=(0.003, 0.002, 0.016),
        friction={
            "acrylic": (0.24, 0.19),
            "silicone": (0.68, 0.57),
            "fabric": (0.42, 0.35),
        },
    ),
}


@dataclass
class TiltMeasurement:
    tilt_deg: float
    forces_N: np.ndarray  # Net (tared) normal forces [F1, F2, F3] in Newtons
    raw_forces_N: np.ndarray  # Untared normal forces in Newtons
    tare_forces_N: np.ndarray  # Empty-table tare forces in Newtons


@dataclass
class RawMagneticSample:
    phi_deg: float
    z_m: float
    pos_body_m: np.ndarray  # (3,) sensor position in body frame [m]
    b_meas_lab_T: np.ndarray  # (3,) measured lab-frame field [T]
    b_tare_lab_T: np.ndarray  # (3,) empty-table lab-frame background [T]
    delta_b_body_T: np.ndarray  # (3,) tared body-frame anomaly via R_z(-phi) [T]


def list_profiles() -> List[ProfileInfo]:
    """Return metadata for all available mock hardware profiles."""
    result: List[ProfileInfo] = []
    for profile in PROFILES.values():
        result.append(
            ProfileInfo(
                id=profile.id,
                name=profile.name,
                description=profile.description,
                dimensions_m=list(profile.dimensions_m),
                nominal_mass_kg=profile.mass_kg,
                available_surfaces=["acrylic", "silicone", "fabric"],
            )
        )
    return result


def get_profile(profile_id: ProfileId) -> ObjectProfile:
    if profile_id not in PROFILES:
        raise ValueError(f"Unknown profile_id: {profile_id}")
    return PROFILES[profile_id]


def get_surface_friction_map(profile: ObjectProfile) -> Dict[SurfaceType, FrictionPair]:
    return {
        surface: FrictionPair(mu_s=pair[0], mu_k=pair[1])
        for surface, pair in profile.friction.items()
    }


def _build_box_mesh(dimensions_m: Tuple[float, float, float]) -> GeometryData:
    """Build a watertight CCW outward-oriented box mesh resting on z = 0."""
    lx, ly, lz = dimensions_m
    hx, hy = lx / 2.0, ly / 2.0
    vertices = [
        [-hx, -hy, 0.0],
        [hx, -hy, 0.0],
        [hx, hy, 0.0],
        [-hx, hy, 0.0],
        [-hx, -hy, lz],
        [hx, -hy, lz],
        [hx, hy, lz],
        [-hx, hy, lz],
    ]
    faces = [
        # Bottom (z=0, normal -Z)
        [0, 3, 2],
        [0, 2, 1],
        # Top (z=lz, normal +Z)
        [4, 5, 6],
        [4, 6, 7],
        # -Y face (normal -Y)
        [0, 1, 5],
        [0, 5, 4],
        # +Y face (normal +Y)
        [2, 3, 7],
        [2, 7, 6],
        # +X face (normal +X)
        [1, 2, 6],
        [1, 6, 5],
        # -X face (normal -X)
        [3, 0, 4],
        [3, 4, 7],
    ]
    return GeometryData(
        kind="box",
        dimensions_m=[round(lx, 6), round(ly, 6), round(lz, 6)],
        vertices=vertices,
        faces=faces,
    )


def _build_gaming_mouse_mesh(dimensions_m: Tuple[float, float, float]) -> GeometryData:
    """Build a watertight sculpted ergonomic mouse shell resting on z = 0.

    Features a flat base at z=0, nearly vertical grip sidewalls for realistic
    parallel-jaw Force-Closure grasps, a rear-biased ergonomic palm hump,
    and a tapered front button slope.
    """
    lx, ly, lz = dimensions_m
    hx, hy = lx / 2.0, ly / 2.0

    n_theta = 24
    ring_s = [0.0, 0.14, 0.28, 0.44, 0.62, 0.78, 0.91]
    n_rings = len(ring_s)
    x_apex = -0.010

    raw_rings: List[np.ndarray] = []
    for s in ring_s:
        ring_pts = np.zeros((n_theta, 3), dtype=float)
        if s <= 0.30:
            # Nearly vertical grip sidewalls
            r_scale = 1.0 - 0.03 * (s / 0.30)
            z_base_frac = s * 1.15  # reaches ~0.345 of max height at top of sidewall
        else:
            t = (s - 0.30) / 0.70  # 0..1 along upper dome
            r_scale = 0.97 * math.cos(t * math.pi / 2.0)
            z_base_frac = 0.345 + 0.655 * math.sin(t * math.pi / 2.0)

        for j in range(n_theta):
            angle = 2.0 * math.pi * j / n_theta
            ca = math.cos(angle)
            sa = math.sin(angle)

            # Ergonomic planform: slightly tapered nose (+X) and rounded palm (-X)
            width_taper = 1.0 - 0.10 * max(0.0, ca) - 0.06 * (ca * ca)
            x_rim = hx * ca
            y_rim = hy * sa * width_taper

            x = x_apex * (1.0 - r_scale) + x_rim * r_scale
            y = y_rim * r_scale

            # Longitudinal height profile: palm hump peaks near x = -0.010, slopes down toward front (+X)
            if s == 0.0:
                z = 0.0
            else:
                x_norm = x / hx  # [-1, 1]
                # Smooth hump factor in (0.55, 1.0]
                hump = 1.0 - 0.28 * max(0.0, x_norm + 0.15) ** 1.6 - 0.12 * max(0.0, -x_norm - 0.25) ** 1.8
                hump = max(0.45, min(1.0, hump))
                # Blend hump modulation smoothly toward 1.0 near the apex
                z = lz * z_base_frac * (hump * (1.0 - 0.5 * s) + 0.5 * s)

            ring_pts[j] = [x, y, z]
        raw_rings.append(ring_pts)

    # Assemble vertices: [bottom_center, ring_0..., ..., ring_{n-1}..., top_apex]
    pts = np.vstack(
        [
            np.array([[0.0, 0.0, 0.0]]),
            *raw_rings,
            np.array([[x_apex, 0.0, lz]]),
        ]
    )

    # Normalize X, Y, Z to match exact dimensions_m while keeping z_min = 0.0
    x_min, x_max = float(pts[:, 0].min()), float(pts[:, 0].max())
    y_min, y_max = float(pts[:, 1].min()), float(pts[:, 1].max())
    z_max = float(pts[:, 2].max())

    pts[:, 0] = (pts[:, 0] - 0.5 * (x_min + x_max)) * (lx / (x_max - x_min))
    pts[:, 1] = (pts[:, 1] - 0.5 * (y_min + y_max)) * (ly / (y_max - y_min))
    pts[:, 2] = pts[:, 2] * (lz / z_max)

    # Ensure bottom center and bottom ring lie strictly on z = 0
    pts[0, 2] = 0.0
    pts[1 : 1 + n_theta, 2] = 0.0

    faces: List[List[int]] = []
    bottom_idx = 0
    apex_idx = 1 + n_rings * n_theta

    # Bottom cap (normal -Z)
    for j in range(n_theta):
        j_next = (j + 1) % n_theta
        faces.append([bottom_idx, 1 + j_next, 1 + j])

    # Sidewalls & dome quads (outward normals)
    for r in range(n_rings - 1):
        base_r = 1 + r * n_theta
        base_next = 1 + (r + 1) * n_theta
        for j in range(n_theta):
            j_next = (j + 1) % n_theta
            a0 = base_r + j
            a1 = base_r + j_next
            b0 = base_next + j
            b1 = base_next + j_next
            faces.append([a0, a1, b1])
            faces.append([a0, b1, b0])

    # Top dome cap to apex (normal +Z / outward)
    last_base = 1 + (n_rings - 1) * n_theta
    for j in range(n_theta):
        j_next = (j + 1) % n_theta
        faces.append([last_base + j, last_base + j_next, apex_idx])

    vertices_list = [[round(float(v[0]), 6), round(float(v[1]), 6), round(float(v[2]), 6)] for v in pts]
    return GeometryData(
        kind="mesh",
        dimensions_m=[round(lx, 6), round(ly, 6), round(lz, 6)],
        vertices=vertices_list,
        faces=faces,
    )


def _build_l_bracket_mesh(dimensions_m: Tuple[float, float, float]) -> GeometryData:
    """Build a watertight, non-convex L-shaped CNC bracket mesh resting on z = 0.

    Profile in the X-Z plane extruded along Y in [-ly/2, +ly/2]:
    - Horizontal base: x in [-lx/2, +lx/2], z in [0, base_h]  (base_h = 0.018 m)
    - Vertical flange: x in [-lx/2, -lx/2 + flange_w], z in [0, lz] (flange_w = 0.022 m)
    Produces 12 vertices, 20 outward-oriented CCW triangles (Euler V - E + F = 2).
    """
    lx, ly, lz = dimensions_m
    hx, hy = lx / 2.0, ly / 2.0
    base_h = min(0.018, lz * 0.25)
    flange_w = min(0.022, lx * 0.25)

    # 6-vertex L-polygon in (X, Z), CCW when viewed from -Y
    profile_xz = [
        (-hx, 0.0),               # 0: bottom-left
        (hx, 0.0),                # 1: bottom-right
        (hx, base_h),             # 2: base top-right
        (-hx + flange_w, base_h), # 3: inner concave corner
        (-hx + flange_w, lz),     # 4: flange top-right
        (-hx, lz),                # 5: flange top-left
    ]

    vertices: List[List[float]] = []
    # Front face at y = -hy (indices 0..5)
    for x, z in profile_xz:
        vertices.append([round(x, 6), round(-hy, 6), round(z, 6)])
    # Back face at y = +hy (indices 6..11)
    for x, z in profile_xz:
        vertices.append([round(x, 6), round(hy, 6), round(z, 6)])

    faces: List[List[int]] = [
        # Front cap (y = -hy, outward normal -Y)
        [0, 1, 2],
        [0, 2, 3],
        [0, 3, 4],
        [0, 4, 5],
        # Back cap (y = +hy, outward normal +Y)
        [6, 8, 7],
        [6, 9, 8],
        [6, 10, 9],
        [6, 11, 10],
    ]

    # 6 perimeter side quads connecting front (i) to back (i + 6)
    n_poly = len(profile_xz)
    for i in range(n_poly):
        i_next = (i + 1) % n_poly
        faces.append([i, i + n_poly, i_next + n_poly])
        faces.append([i, i_next + n_poly, i_next])

    return GeometryData(
        kind="mesh",
        dimensions_m=[round(lx, 6), round(ly, 6), round(lz, 6)],
        vertices=vertices,
        faces=faces,
    )


def build_profile_geometry(profile: ObjectProfile) -> GeometryData:
    """Return deterministic watertight triangular mesh for the profile."""
    if profile.kind == "box":
        return _build_box_mesh(profile.dimensions_m)
    if profile.id == "l_bracket":
        return _build_l_bracket_mesh(profile.dimensions_m)
    return _build_gaming_mouse_mesh(profile.dimensions_m)


def load_cell_positions_xy() -> np.ndarray:
    """Return (3, 2) array of load cell (x, y) coordinates in meters."""
    coords = []
    for deg in LOAD_CELL_ANGLES_DEG:
        rad = math.radians(deg)
        coords.append([LOAD_CELL_RADIUS_M * math.cos(rad), LOAD_CELL_RADIUS_M * math.sin(rad)])
    return np.array(coords, dtype=float)


def _solve_load_cell_forces(
    mass_kg: float,
    com_m: Tuple[float, float, float],
    tilt_deg: float,
    z_offset_m: float = LOAD_CELL_Z_OFFSET_M,
) -> np.ndarray:
    """Solve exact static equilibrium normal forces [F1, F2, F3] in Newtons.

    Tilting by `tilt_deg` around +Y tilts +X downward, so:
        sum(F_n,i) = M * g * cos(theta)
        sum(x_i * F_n,i) = M * g * cos(theta) * (x_cm + (z_cm + z_offset) * tan(theta))
        sum(y_i * F_n,i) = M * g * cos(theta) * y_cm
    """
    theta = math.radians(tilt_deg)
    cos_t = math.cos(theta)
    tan_t = math.tan(theta)

    total_fn = mass_kg * GRAVITY_M_S2 * cos_t
    x_cm, y_cm, z_cm = com_m
    x_proj = x_cm + (z_cm + z_offset_m) * tan_t

    pos = load_cell_positions_xy()
    A = np.array(
        [
            [1.0, 1.0, 1.0],
            [pos[0, 0], pos[1, 0], pos[2, 0]],
            [pos[0, 1], pos[1, 1], pos[2, 1]],
        ],
        dtype=float,
    )
    rhs = np.array([total_fn, total_fn * x_proj, total_fn * y_cm], dtype=float)
    return np.linalg.solve(A, rhs)


def dipole_field_T(
    sensor_pos_m: np.ndarray,
    dipole_pos_m: np.ndarray,
    moment_Am2: np.ndarray,
) -> np.ndarray:
    """Compute magnetic dipole field B(r) in Tesla (SI units).

    Supports both single position (3,) and batch of positions (N, 3).
    """
    r = sensor_pos_m - dipole_pos_m
    if r.ndim == 1:
        r_norm = float(np.linalg.norm(r))
        if r_norm < 1e-9:
            return np.zeros(3, dtype=float)
        m_dot_r = float(np.dot(moment_Am2, r))
        return MU0_OVER_4PI * (3.0 * m_dot_r * r / (r_norm**5) - moment_Am2 / (r_norm**3))

    r_norm = np.linalg.norm(r, axis=1, keepdims=True)
    r_norm = np.maximum(r_norm, 1e-9)
    m_dot_r = np.sum(r * moment_Am2[None, :], axis=1, keepdims=True)
    return MU0_OVER_4PI * (3.0 * m_dot_r * r / (r_norm**5) - moment_Am2[None, :] / (r_norm**3))


def rotation_z(phi_rad: float) -> np.ndarray:
    """3x3 rotation matrix around +Z by angle phi_rad."""
    c = math.cos(phi_rad)
    s = math.sin(phi_rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=float)


class MockHardware:
    """Seeded deterministic hardware simulator for TwinForge 3D."""

    def __init__(self, profile_id: ProfileId, seed: int = 42) -> None:
        self.profile = get_profile(profile_id)
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        # Empty platter physical properties for realistic angle-dependent tare
        self._table_mass_kg = 0.180
        self._table_com_m = (0.0008, -0.0005, -0.004)
        # Sensor noise standard deviations
        self._load_cell_noise_N = 0.00004 * GRAVITY_M_S2  # ~0.04 g RMS per cell
        self._mag_noise_T = 0.06e-6  # 0.06 uT RMS (realistic for MMC5983MA)
        # Lab ambient Earth magnetic field in Tesla
        self._earth_field_lab_T = np.array([21.4e-6, -4.8e-6, -43.2e-6], dtype=float)

    def get_geometry(self) -> GeometryData:
        return build_profile_geometry(self.profile)

    def _measure_tilt_sequence(
        self,
        com_m: Tuple[float, float, float],
        tilt_angles_deg: Tuple[float, ...] = DEFAULT_TILT_ANGLES_DEG,
    ) -> List[TiltMeasurement]:
        measurements: List[TiltMeasurement] = []
        for tilt_deg in tilt_angles_deg:
            f_table_true = _solve_load_cell_forces(
                self._table_mass_kg, self._table_com_m, tilt_deg
            )
            f_obj_true = _solve_load_cell_forces(
                self.profile.mass_kg, com_m, tilt_deg
            )
            tare_meas = f_table_true + self.rng.normal(0.0, self._load_cell_noise_N, size=3)
            raw_meas = (
                f_table_true
                + f_obj_true
                + self.rng.normal(0.0, self._load_cell_noise_N, size=3)
            )
            net_forces = raw_meas - tare_meas
            measurements.append(
                TiltMeasurement(
                    tilt_deg=float(tilt_deg),
                    forces_N=net_forces,
                    raw_forces_N=raw_meas,
                    tare_forces_N=tare_meas,
                )
            )
        return measurements

    def measure_upright_tilt_sweep(
        self, tilt_angles_deg: Tuple[float, ...] = DEFAULT_TILT_ANGLES_DEG
    ) -> List[TiltMeasurement]:
        """Measure 3x HX711 normal forces across tilt angles for upright object."""
        return self._measure_tilt_sequence(self.profile.true_com_m, tilt_angles_deg)

    def measure_flipped_tilt_sweep(
        self, tilt_angles_deg: Tuple[float, ...] = DEFAULT_TILT_ANGLES_DEG
    ) -> List[TiltMeasurement]:
        """Measure 3x HX711 normal forces after 180 deg flip around the X-axis.

        For an object of height H flipped 180 deg about X and resting on z=0,
        the flipped CoM in table coordinates is (x_cm, -y_cm, H - z_cm).
        """
        x_cm, y_cm, z_cm = self.profile.true_com_m
        height_m = self.profile.dimensions_m[2]
        flipped_com = (x_cm, -y_cm, height_m - z_cm)
        return self._measure_tilt_sequence(flipped_com, tilt_angles_deg)

    def measure_cylindrical_magnetic_scan(
        self,
        sensor_radius_m: float = MAG_SENSOR_RADIUS_M,
        num_angles: int = MAG_NUM_ANGLES,
        z_heights_m: Tuple[float, ...] = MAG_Z_HEIGHTS_M,
    ) -> List[RawMagneticSample]:
        """Simulate cylindrical magnetic scan with lab background + tare + R_z(-phi).

        The sensor sits on the fixed Z-rail at lab coordinates (R_s, 0, z).
        The turntable rotates the object by +phi around +Z, so in body frame
        the sensor is at R_z(-phi) @ (R_s, 0, z).
        """
        dipole_pos = np.array(self.profile.true_dipole_pos_m, dtype=float)
        dipole_moment = np.array(self.profile.true_dipole_moment_Am2, dtype=float)
        sensor_lab_xy = np.array([sensor_radius_m, 0.0, 0.0], dtype=float)

        samples: List[RawMagneticSample] = []
        for z_m in z_heights_m:
            # Slight Z-dependent lab background gradient from stepper/rail
            b_bg_lab = self._earth_field_lab_T + np.array([0.8e-6 * z_m, -0.5e-6 * z_m, 1.2e-6 * z_m])
            sensor_lab = sensor_lab_xy + np.array([0.0, 0.0, z_m])

            for k in range(num_angles):
                phi_deg = (360.0 * k) / num_angles
                phi_rad = math.radians(phi_deg)
                r_neg = rotation_z(-phi_rad)
                r_pos = rotation_z(phi_rad)

                pos_body = r_neg @ sensor_lab
                b_dipole_body = dipole_field_T(pos_body, dipole_pos, dipole_moment)
                b_dipole_lab = r_pos @ b_dipole_body

                b_tare_lab = b_bg_lab + self.rng.normal(0.0, self._mag_noise_T, size=3)
                b_meas_lab = b_bg_lab + b_dipole_lab + self.rng.normal(0.0, self._mag_noise_T, size=3)

                delta_b_lab = b_meas_lab - b_tare_lab
                delta_b_body = r_neg @ delta_b_lab

                samples.append(
                    RawMagneticSample(
                        phi_deg=round(phi_deg, 3),
                        z_m=round(float(z_m), 6),
                        pos_body_m=pos_body,
                        b_meas_lab_T=b_meas_lab,
                        b_tare_lab_T=b_tare_lab,
                        delta_b_body_T=delta_b_body,
                    )
                )
        return samples

    def measure_incline_slide_curve(
        self,
        surface: SurfaceType,
        duration_s: float = 0.65,
        fps: int = 120,
    ) -> Tuple[float, bool, List[Tuple[float, float]]]:
        """Simulate a 120 fps noisy incline-plane slide displacement curve s(t).

        Returns:
            (test_angle_deg, slipped, curve_points)
            where curve_points is a list of (t_s, displacement_mm) tuples.
        """
        mu_s, mu_k = self.profile.friction[surface]
        critical_angle_deg = math.degrees(math.atan(mu_s))
        n_frames = max(2, int(round(duration_s * fps)) + 1)
        times = np.linspace(0.0, duration_s, n_frames)

        if critical_angle_deg >= 40.0:
            zero_curve = [(round(float(t), 5), 0.0) for t in times]
            return 40.0, False, zero_curve

        # Choose a test angle safely above atan(mu_s) while respecting the 40 deg tilt ceiling
        test_angle_deg = min(39.5, round(critical_angle_deg + 8.0, 2))
        if test_angle_deg <= critical_angle_deg + 0.25:
            zero_curve = [(round(float(t), 5), 0.0) for t in times]
            return test_angle_deg, False, zero_curve

        theta = math.radians(test_angle_deg)
        accel_m_s2 = GRAVITY_M_S2 * (math.sin(theta) - mu_k * math.cos(theta))
        if accel_m_s2 <= 1e-6:
            zero_curve = [(round(float(t), 5), 0.0) for t in times]
            return test_angle_deg, False, zero_curve

        s_ideal_mm = 0.5 * accel_m_s2 * (times**2) * 1000.0
        noise_mm = self.rng.normal(0.0, 0.4, size=n_frames)
        noise_mm[0] = 0.0
        s_noisy_mm = np.maximum(0.0, s_ideal_mm + noise_mm)

        curve_points = [
            (round(float(t), 5), round(float(s), 3))
            for t, s in zip(times, s_noisy_mm)
        ]
        return test_angle_deg, True, curve_points
