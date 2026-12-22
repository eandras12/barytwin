import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { FrictionLab } from '../components/FrictionLab';
import { LayerSwitcher } from '../components/LayerSwitcher';
import { TelemetryPanel } from '../components/TelemetryPanel';
import { TwinViewport } from '../components/TwinViewport';
import type { DigitalTwinResult, HardwareStatusResponse, TelemetryFrame } from '../types/twin';
import { canScan, exportUrl, flipStatus, matchesRequest, readExportBlob, sensorSample } from './acquisition';

const serial: HardwareStatusResponse = {
  mode: 'serial', connected: true, calibrated: true, active_port: 'loop', available_ports: [],
};
const pair = { mu_s: 0.9, mu_k: 0.8 };
const twin: DigitalTwinResult = {
  profile_id: 'trick_cube', surface: 'silicone', scan_id: 'scan-1', source: 'loopback',
  coordinate_frame: 'z_up_meters', name: 'Test box',
  geometry: { kind: 'box', dimensions_m: [0.06, 0.06, 0.06], vertices: [], faces: [] },
  physics_com: {
    mass_kg: 0.3, com_m: [0, 0, 0.03], com_flipped_m: null,
    cross_validation_error_mm: null, passed_validation: false, tilt_regression_r2: 1,
    active_friction: { surface: 'silicone', ...pair, critical_angle_deg: 42, exceeds_40deg_ceiling: true },
    surface_friction: { acrylic: pair, fabric: pair, silicone: pair },
  },
  magnetic_xray: { dipole: null, samples: [], max_anomaly_uT: 0, sensor_radius_m: 0.095 },
  grasp_synthesis: {
    gripper_surface: 'silicone', mu_s: 0.9, friction_cone_half_angle_deg: 42, candidates: [], best_grasp: null,
  },
  sim2real: {
    engine: 'mujoco', mujoco_version: 'test', surface: 'silicone', test_angle_deg: 40,
    slipped: false, mu_k_measured_est: 0.8, mu_k_calibrated: 0.8,
    rmse_mm: 0, measured_curve: [], simulated_curve: [],
  },
};

describe('scan evidence', () => {
  it('requires known mode, connection and calibration before a serial scan', () => {
    expect(canScan(null)).toBe(false);
    expect(canScan({ ...serial, connected: false })).toBe(false);
    expect(canScan({ ...serial, calibrated: undefined })).toBe(false);
    expect(canScan({ ...serial, calibrated: false })).toBe(false);
    expect(canScan(serial)).toBe(true);
    expect(canScan({ ...serial, mode: 'mock', connected: false, calibrated: false })).toBe(true);
  });

  it('rejects source, specimen, surface or ID mismatches', () => {
    const req = { profile_id: 'trick_cube', surface: 'silicone', seed: 42, expected_mode: 'serial' } as const;
    expect(matchesRequest(twin, req)).toBe(true);
    expect(matchesRequest({ ...twin, source: 'serial' }, req)).toBe(true);
    expect(matchesRequest({ ...twin, source: 'mock' }, req)).toBe(false);
    expect(matchesRequest({ ...twin, scan_id: '' }, req)).toBe(false);
    expect(matchesRequest(twin, { ...req, expected_mode: 'mock' })).toBe(false);
    expect(matchesRequest(twin, { ...req, profile_id: 'gaming_mouse' })).toBe(false);
    expect(matchesRequest(twin, { ...req, surface: 'fabric' })).toBe(false);
  });

  it('binds every file download to the displayed result', () => {
    expect(() => exportUrl('', 'urdf', '')).toThrow();
    for (const fmt of ['urdf', 'glb', 'mjcf', 'hull/0.stl'] as const) {
      expect(exportUrl('', fmt, 'a/b&c')).toBe(`/api/twin/export/${fmt}?scan_id=a%2Fb%26c`);
    }
  });

  it.each([
    [null, 'loopback'],
    ['scan-2', 'loopback'],
    ['scan-1', null],
    ['scan-1', 'serial'],
    ['scan-1', 'mock'],
  ])('rejects export ID %s and source %s before reading the file', async (id, source) => {
    const headers = new Headers();
    if (id) headers.set('X-Scan-ID', id);
    if (source) headers.set('X-Twin-Source', source);
    const response = new Response('<robot/>', { headers });
    await expect(readExportBlob(response, twin)).rejects.toThrow(/Export/);
    expect(response.bodyUsed).toBe(false);
  });

  it('accepts a nonempty export from the displayed scan and source', async () => {
    const headers = { 'X-Scan-ID': 'scan-1', 'X-Twin-Source': 'loopback' };
    const file = await readExportBlob(new Response('<robot/>', { headers }), twin);
    expect(await file.text()).toBe('<robot/>');
    await expect(readExportBlob(new Response('', { headers }), twin)).rejects.toThrow('Export is empty.');
  });

  it('ignores malformed sensor vectors and progress-only frames', () => {
    const frame: TelemetryFrame = {
      type: 'telemetry', phase: 'com_tilt_scan', progress: 0.35, timestamp: 1,
      load_cells_g: [85, 100, 103], mag_uT: [10, 0, 0], tilt_deg: 24, rotation_deg: 0, z_mm: 70,
    };
    expect(sensorSample(frame)).toBe(frame);
    expect(sensorSample({ ...frame, load_cells_g: [0, NaN, 0] })).toBeNull();
    expect(sensorSample({ ...frame, phase: 'sim2real_calibration' })).toBeNull();
    expect(sensorSample(null)).toBeNull();
  });

  it('requires both the flipped reading and its error even if the server says PASS', () => {
    const com = { ...twin.physics_com, passed_validation: true };
    expect(flipStatus(com)).toBe('Unverified');
    expect(flipStatus({ ...com, cross_validation_error_mm: 0 })).toBe('Unverified');
    const complete = { ...com, cross_validation_error_mm: 0.2, com_flipped_m: com.com_m };
    expect(flipStatus(complete)).toBe('Pass');
    expect(flipStatus({ ...complete, passed_validation: false })).toBe('Fail');
  });

  it('shows missing flip, dipole and telemetry without fabricated measurements', () => {
    const layers = { mesh: true, com: true, magnetic: true, grasp: true, coacd: true };
    const html = renderToStaticMarkup(<>
      <LayerSwitcher twin={twin} layers={layers} onToggle={vi.fn()} />
      <TwinViewport twin={twin} layers={layers} isLoading={false} />
      <TelemetryPanel
        twin={twin} selectedProfile={twin.profile_id} selectedSurface={twin.surface} telemetry={null}
        getExportUrl={vi.fn()} hardwareStatus={serial} hardwareMessage={null} hardwareFallbackUsed={false}
        isLoading={false} isScanning={false} isSwitchingHardware={false} isCalibratingHardware={false}
        onSelectSurface={vi.fn()} onRefreshPorts={vi.fn()} onSwitchHardwareMode={vi.fn()}
        onCalibrateEmptyTable={vi.fn()}
      />
    </>);
    expect(html).toContain('Unverified');
    expect(html).toContain('No flip sample');
    expect(html).toContain('No reliable fit');
    expect(html).toContain('No live sample');
    expect(html).toContain('32°');
    expect(html).toContain('USB STOP');
    expect(html).not.toContain('100.0 / 100.0 / 100.0');
    expect(html).not.toContain('RMSE');
  });

  it('does not present a no-slip curve as a kinetic fit or reuse results on another surface', () => {
    const render = (result: DigitalTwinResult) => renderToStaticMarkup(
      <FrictionLab twin={result} selectedSurface="silicone" onSelectSurface={vi.fn()} />
    );
    expect(render(twin)).toContain('Kinetic friction was not fitted');
    expect(render(twin)).not.toContain('RMSE');
    const fitted = { ...twin.sim2real!, slipped: true };
    expect(render({ ...twin, sim2real: fitted })).toContain('RMSE');
    expect(render({ ...twin, sim2real: { ...fitted, surface: 'fabric' } })).not.toContain('RMSE');
  });
});
