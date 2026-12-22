export type Vec3 = [number, number, number];
export type TriFace = [number, number, number];
export type SurfaceType = 'acrylic' | 'silicone' | 'fabric';

export interface ProfileInfo {
  id: string;
  name: string;
  description?: string;
  nominal_mass_kg?: number;
  mass_kg?: number;
  dimensions_m?: Vec3;
  default_surface?: SurfaceType;
}

export interface HealthResponse {
  status: string;
  mode: string;
  version: string;
}

export interface GeometryData {
  kind: string;
  dimensions_m: Vec3;
  vertices: Vec3[];
  faces: TriFace[];
}

export interface SurfaceFrictionPair {
  mu_s: number;
  mu_k: number;
}

export interface ActiveFriction {
  surface: SurfaceType;
  mu_s: number;
  mu_k: number;
  critical_angle_deg: number;
  exceeds_40deg_ceiling: boolean;
}

export interface PhysicsComData {
  mass_kg: number;
  com_m: Vec3;
  com_flipped_m: Vec3 | null;
  cross_validation_error_mm: number | null;
  passed_validation: boolean;
  tilt_regression_r2: number;
  surface_friction: Record<SurfaceType, SurfaceFrictionPair>;
  active_friction: ActiveFriction;
}

export interface MagneticSample {
  phi_deg: number;
  z_m: number;
  pos_m: Vec3;
  delta_b_uT: Vec3;
  magnitude_uT: number;
}

export interface MagneticDipole {
  position_m: Vec3;
  moment_Am2: Vec3;
  r2: number;
  rmse_uT: number;
  position_error_mm: number | null;
}

export interface MagneticXRayData {
  sensor_radius_m: number;
  samples: MagneticSample[];
  dipole: MagneticDipole | null;
  max_anomaly_uT: number;
}

export interface GraspCandidate {
  rank: number;
  p1_m: Vec3;
  p2_m: Vec3;
  n1: Vec3;
  n2: Vec3;
  width_m: number;
  com_moment_arm_m: number;
  force_closure: boolean;
  quality_score: number;
}

export interface GraspSynthesisData {
  gripper_surface: string;
  mu_s: number;
  friction_cone_half_angle_deg: number;
  candidates: GraspCandidate[];
  best_grasp: GraspCandidate | null;
}

export interface CoacdHull {
  index: number;
  vertices: Vec3[];
  faces: TriFace[];
  volume_cm3: number;
}

export interface CoacdCollisionData {
  adapter_used: string;
  hull_count: number;
  total_volume_cm3: number;
  concave_input: boolean;
  hulls: CoacdHull[];
}

export interface Sim2RealCurvePoint {
  t_s: number;
  displacement_mm: number;
}

export interface Sim2RealCalibrationData {
  engine: string;
  mujoco_version: string;
  surface: SurfaceType;
  test_angle_deg: number;
  slipped: boolean;
  mu_k_measured_est: number;
  mu_k_calibrated: number;
  rmse_mm: number;
  measured_curve: Sim2RealCurvePoint[];
  simulated_curve: Sim2RealCurvePoint[];
}

export type ExportFormat = 'urdf' | 'mjcf' | 'glb' | `hull/${number}.stl`;
export type HardwareMode = 'mock' | 'serial';
export type AiProvider = 'offline_heuristic' | 'gemini_api';
export type FrictionRiskLevel = 'low' | 'medium' | 'high';

export interface OpticalFlowResult {
  fps: number;
  frame_count: number;
  tracked_features: number;
  slip_detected: boolean;
  tip_over_detected: boolean;
  slip_onset_angle_deg: number | null;
  mu_s_cv: number | null;
  mu_k_cv: number | null;
  peak_displacement_mm: number;
  max_rotation_deg: number;
  confidence: number;
}

export interface AiAnalysisResult {
  provider: AiProvider | string;
  model: string;
  object_category: string;
  summary: string;
  hidden_metal_alert: boolean;
  hidden_metal_detail: string;
  grasp_recommendation: string;
  friction_risk_level: FrictionRiskLevel | string;
  engineering_notes: string[];
}

export interface SerialPortInfo {
  device: string;
  description: string;
}

export interface HardwareStatusResponse {
  mode: HardwareMode;
  active_port: string | null;
  connected: boolean;
  calibrated?: boolean;
  available_ports: SerialPortInfo[];
}

export interface HardwareCalibrationResponse {
  calibrated: boolean;
  tilt_points: number;
  magnetic_points: number;
  message: string;
}

export interface HardwareModeResponse {
  mode: HardwareMode;
  active_port: string | null;
  connected: boolean;
  fallback_used?: boolean;
  message: string;
}

export interface DigitalTwinResult {
  source: 'mock' | 'loopback' | 'serial';
  scan_id: string;
  profile_id: string;
  name: string;
  surface: SurfaceType;
  coordinate_frame: string;
  geometry: GeometryData;
  physics_com: PhysicsComData;
  magnetic_xray: MagneticXRayData;
  grasp_synthesis: GraspSynthesisData;
  coacd_collision?: CoacdCollisionData;
  sim2real?: Sim2RealCalibrationData;
  optical_flow?: OpticalFlowResult;
  ai_analysis?: AiAnalysisResult;
}

export interface TelemetryFrame {
  type: 'telemetry';
  phase: string;
  progress: number;
  tilt_deg: number;
  rotation_deg: number;
  z_mm: number;
  load_cells_g: Vec3;
  mag_uT: Vec3;
  timestamp: number;
}

export interface ScanCompleteMessage {
  type: 'scan_complete';
  result: DigitalTwinResult;
}

export interface WsErrorMessage {
  type: 'error';
  message: string;
}

export type WsServerMessage = TelemetryFrame | ScanCompleteMessage | WsErrorMessage;

export interface LayerVisibility {
  mesh: boolean;
  com: boolean;
  magnetic: boolean;
  grasp: boolean;
  coacd: boolean;
}
