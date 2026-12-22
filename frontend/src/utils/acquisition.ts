import type {
  DigitalTwinResult,
  ExportFormat,
  HardwareMode,
  HardwareStatusResponse,
  PhysicsComData,
  SurfaceType,
  TelemetryFrame,
} from '../types/twin';

export interface ScanRequest {
  profile_id: string;
  surface: SurfaceType;
  expected_mode: HardwareMode;
  seed: number;
}

export function canScan(status: HardwareStatusResponse | null): boolean {
  return status?.mode === 'mock' ||
    (status?.mode === 'serial' && status.connected && status.calibrated === true);
}

export function matchesMode(result: DigitalTwinResult, mode: HardwareMode): boolean {
  if (!result?.scan_id) return false;
  return mode === 'mock' ? result.source === 'mock' :
    mode === 'serial' && (result.source === 'serial' || result.source === 'loopback');
}

export function matchesRequest(result: DigitalTwinResult, request: ScanRequest): boolean {
  return matchesMode(result, request.expected_mode) &&
    result.profile_id === request.profile_id && result.surface === request.surface;
}

export function exportUrl(baseUrl: string, fmt: ExportFormat, scanId: string): string {
  if (!scanId) throw new Error('Missing scan ID. Refresh the result before exporting.');
  return `${baseUrl}/api/twin/export/${fmt}?scan_id=${encodeURIComponent(scanId)}`;
}

export async function readExportBlob(response: Response, twin: DigitalTwinResult): Promise<Blob> {
  const responseId = response.headers.get('x-scan-id');
  const source = response.headers.get('x-twin-source');
  if (!responseId || responseId !== twin.scan_id || !source || source !== twin.source) {
    throw new Error('Export blocked. Scan ID or source is missing or incorrect.');
  }
  const blob = await response.blob();
  if (!blob.size) throw new Error('Export is empty.');
  return blob;
}

export function flipStatus(com: PhysicsComData): 'Unverified' | 'Pass' | 'Fail' {
  if (!com.com_flipped_m || com.cross_validation_error_mm == null) return 'Unverified';
  return com.passed_validation ? 'Pass' : 'Fail';
}

// Only the acquisition phases carry sensor samples. Other phases report progress.
export function sensorSample(frame: TelemetryFrame | null): TelemetryFrame | null {
  if (!frame || !['homing', 'com_tilt_scan', 'magnetic_xray'].includes(frame.phase)) return null;
  const validVector = (v: unknown) =>
    Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
  return validVector(frame.load_cells_g) && validVector(frame.mag_uT) &&
    [frame.tilt_deg, frame.rotation_deg, frame.z_mm].every(Number.isFinite) ? frame : null;
}
