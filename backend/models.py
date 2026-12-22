"""Pydantic v2 data contracts for BaryTwin (V1.6).

Coordinate frame: right-handed Z-up in SI units (meters, kilograms, radians,
Tesla internally / microtesla in API, A*m^2 for magnetic dipole moment).
"""

from __future__ import annotations

from typing import Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

ProfileId = Literal["trick_cube", "gaming_mouse", "l_bracket"]
SurfaceType = Literal["acrylic", "silicone", "fabric"]
HardwareMode = Literal["mock", "serial"]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    mode: HardwareMode = "mock"
    version: str = "1.6.0"


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_mode: HardwareMode = "mock"
    profile_id: ProfileId = "trick_cube"
    surface: SurfaceType = "acrylic"
    seed: int = Field(strict=True, default=42, ge=0, le=2**31 - 1)


class ProfileInfo(BaseModel):
    id: ProfileId
    name: str
    description: str
    dimensions_m: list[float]
    nominal_mass_kg: float
    available_surfaces: list[SurfaceType]


class GeometryData(BaseModel):
    kind: Literal["box", "mesh"]
    dimensions_m: list[float]
    vertices: list[list[float]]
    faces: list[list[int]]


class FrictionPair(BaseModel):
    mu_s: float
    mu_k: float


class ActiveFriction(BaseModel):
    surface: SurfaceType
    mu_s: float
    mu_k: float
    critical_angle_deg: float
    exceeds_40deg_ceiling: bool


class PhysicsComResult(BaseModel):
    mass_kg: float
    com_m: list[float]
    com_flipped_m: list[float] | None
    cross_validation_error_mm: float | None
    passed_validation: bool
    tilt_regression_r2: float
    surface_friction: dict[SurfaceType, FrictionPair]
    active_friction: ActiveFriction


class MagneticSample(BaseModel):
    phi_deg: float
    z_m: float
    pos_m: list[float]
    delta_b_uT: list[float]
    magnitude_uT: float


class DipoleEstimate(BaseModel):
    position_m: list[float]
    moment_Am2: list[float]
    r2: float
    rmse_uT: float
    position_error_mm: Optional[float] = None


class MagneticXrayResult(BaseModel):
    sensor_radius_m: float
    samples: list[MagneticSample]
    dipole: DipoleEstimate | None
    max_anomaly_uT: float


class GraspCandidate(BaseModel):
    rank: int
    p1_m: list[float]
    p2_m: list[float]
    n1: list[float]
    n2: list[float]
    width_m: float
    com_moment_arm_m: float
    force_closure: bool
    quality_score: float


class GraspSynthesisResult(BaseModel):
    gripper_surface: SurfaceType
    mu_s: float
    friction_cone_half_angle_deg: float
    candidates: list[GraspCandidate]
    best_grasp: Optional[GraspCandidate] = None


class CoacdHull(BaseModel):
    index: int
    vertices: list[list[float]]
    faces: list[list[int]]
    volume_cm3: float


class CoacdCollisionData(BaseModel):
    adapter_used: str
    hull_count: int
    total_volume_cm3: float
    concave_input: bool
    hulls: list[CoacdHull]


class Sim2RealCurvePoint(BaseModel):
    t_s: float
    displacement_mm: float


class Sim2RealCalibrationData(BaseModel):
    engine: Literal["mujoco"] = "mujoco"
    mujoco_version: str
    surface: SurfaceType
    test_angle_deg: float
    slipped: bool
    mu_k_measured_est: float
    mu_k_calibrated: float
    rmse_mm: float
    measured_curve: list[Sim2RealCurvePoint]
    simulated_curve: list[Sim2RealCurvePoint]


class OpticalFlowResult(BaseModel):
    fps: int
    frame_count: int
    tracked_features: int
    slip_detected: bool
    tip_over_detected: bool
    slip_onset_angle_deg: Optional[float] = None
    mu_s_cv: Optional[float] = None
    mu_k_cv: Optional[float] = None
    peak_displacement_mm: float
    max_rotation_deg: float
    confidence: float


class AiAnalysisResult(BaseModel):
    provider: Literal["offline_heuristic", "gemini_api"]
    model: str = Field(..., max_length=120)
    object_category: str = Field(..., max_length=160)
    summary: str = Field(..., max_length=1200)
    hidden_metal_alert: bool
    hidden_metal_detail: str = Field(..., max_length=400)
    grasp_recommendation: str = Field(..., max_length=600)
    friction_risk_level: Literal["low", "medium", "high"]
    engineering_notes: list[str] = Field(default_factory=list, max_length=12)


class SerialPortInfo(BaseModel):
    device: str
    description: str


class HardwareStatusResponse(BaseModel):
    mode: HardwareMode
    active_port: Optional[str] = None
    connected: bool
    calibrated: bool = False
    available_ports: list[SerialPortInfo]


class HardwareCalibrationResponse(BaseModel):
    calibrated: bool
    tilt_points: int
    magnetic_points: int
    message: str


class HardwareModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: HardwareMode
    port: Optional[str] = None


class HardwareModeResponse(BaseModel):
    mode: HardwareMode
    active_port: Optional[str] = None
    connected: bool
    fallback_used: bool
    message: str


class DigitalTwinResult(BaseModel):
    scan_id: str = Field(default_factory=lambda: uuid4().hex)
    source: Literal["mock", "loopback", "serial"]
    geometry_source: Literal["synthetic"] = "synthetic"
    friction_source: Literal["synthetic"] = "synthetic"
    camera_source: Literal["synthetic"] = "synthetic"
    profile_id: ProfileId
    name: str
    surface: SurfaceType
    coordinate_frame: Literal["z_up_meters"] = "z_up_meters"
    geometry: GeometryData
    physics_com: PhysicsComResult
    magnetic_xray: MagneticXrayResult
    grasp_synthesis: GraspSynthesisResult
    coacd_collision: CoacdCollisionData
    sim2real: Sim2RealCalibrationData
    optical_flow: OpticalFlowResult
    ai_analysis: AiAnalysisResult


class TelemetryFrame(BaseModel):
    type: Literal["telemetry"] = "telemetry"
    phase: str
    progress: float = Field(ge=0.0, le=1.0)
    tilt_deg: float
    rotation_deg: float
    z_mm: float
    load_cells_g: list[float]
    mag_uT: list[float]
    timestamp: float
