import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Download,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import { flipStatus, readExportBlob, sensorSample } from '../utils/acquisition';
import type {
  DigitalTwinResult,
  ExportFormat,
  HardwareMode,
  HardwareStatusResponse,
  SurfaceType,
  TelemetryFrame,
} from '../types/twin';

interface TelemetryPanelProps {
  isLoading: boolean;
  selectedProfile: string;
  selectedSurface: SurfaceType;
  onSelectSurface: (surface: SurfaceType) => void;
  isScanning: boolean;
  telemetry: TelemetryFrame | null;
  twin: DigitalTwinResult | null;
  getExportUrl: (fmt: ExportFormat) => string;
  hardwareStatus: HardwareStatusResponse | null;
  hardwareMessage: string | null;
  hardwareFallbackUsed: boolean;
  isSwitchingHardware: boolean;
  isCalibratingHardware: boolean;
  onRefreshPorts: () => void;
  onSwitchHardwareMode: (mode: HardwareMode, port?: string | null) => void;
  onCalibrateEmptyTable: () => void;
}

const EXPORT_FORMATS: Array<{ fmt: ExportFormat; label: string; desc: string }> = [
  { fmt: 'urdf', label: 'URDF', desc: 'ROS' },
  { fmt: 'mjcf', label: 'MJCF', desc: 'MuJoCo' },
  { fmt: 'glb', label: 'GLB', desc: 'glTF' },
];

const SURFACES: Array<{ id: SurfaceType; label: string }> = [
  { id: 'acrylic', label: 'Acrylic' },
  { id: 'fabric', label: 'Fabric' },
  { id: 'silicone', label: 'Silicone' },
];

function PropRow({
  label,
  value,
  valueClass = 'text-zinc-100',
}: {
  label: string;
  value: React.ReactNode;
  valueClass?: string;
}) {
  return (
    <div className="flex items-center justify-between gap-2 px-3 py-1.5 font-mono text-[11px] tabular-nums">
      <span className="truncate text-zinc-500">{label}</span>
      <span className={`shrink-0 text-right ${valueClass}`}>{value}</span>
    </div>
  );
}

export function TelemetryPanel({
  isLoading,
  selectedProfile,
  selectedSurface,
  onSelectSurface,
  isScanning,
  telemetry,
  twin,
  getExportUrl,
  hardwareStatus,
  hardwareMessage,
  hardwareFallbackUsed,
  isSwitchingHardware,
  isCalibratingHardware,
  onRefreshPorts,
  onSwitchHardwareMode,
  onCalibrateEmptyTable,
}: TelemetryPanelProps) {
  const [exportingFmt, setExportingFmt] = useState<ExportFormat | null>(null);
  const [exportedFmt, setExportedFmt] = useState<ExportFormat | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [selectedPort, setSelectedPort] = useState<string>('');
  const [serialPanelOpen, setSerialPanelOpen] = useState<boolean>(false);

  const availablePorts = hardwareStatus?.available_ports ?? [];
  const activeHardwareMode = hardwareStatus?.mode;

  useEffect(() => {
    if (hardwareStatus?.active_port && hardwareStatus.connected) {
      setSelectedPort(hardwareStatus.active_port);
    } else if (
      availablePorts.length > 0 &&
      (!selectedPort || !availablePorts.some((p) => p.device === selectedPort))
    ) {
      setSelectedPort(availablePorts[0].device);
    } else if (availablePorts.length === 0 && !hardwareStatus?.active_port && selectedPort) {
      setSelectedPort('');
    }
  }, [hardwareStatus?.active_port, hardwareStatus?.connected, availablePorts, selectedPort]);

  const hwLocked = isScanning || isSwitchingHardware || isCalibratingHardware || isLoading;
  const exportLocked = hwLocked || !twin?.scan_id || twin.surface !== selectedSurface ||
    twin.profile_id !== selectedProfile || exportingFmt !== null;

  const handleSelectMock = () => {
    setSerialPanelOpen(false);
    onSwitchHardwareMode('mock', null);
  };

  const handleSelectSerial = () => {
    setSerialPanelOpen(true);
  };

  const handleExport = async (fmt: ExportFormat) => {
    if (exportLocked || !twin) return;
    setExportingFmt(fmt);
    setExportedFmt(null);
    setExportError(null);
    try {
      const res = await fetch(getExportUrl(fmt));
      if (!res.ok) {
        throw new Error(res.status === 409 || res.status === 404
          ? 'Scan is no longer available. Run another scan before exporting.'
          : `HTTP ${res.status} exporting ${fmt}`);
      }
      const blob = await readExportBlob(res, twin);
      const cd = res.headers.get('content-disposition');
      const match = cd?.match(/filename="?([^"]+)"?/i);
      const fallbackName = fmt.startsWith('hull/')
        ? `${twin.profile_id}_${fmt.replace('/', '_')}` : `${twin.profile_id}.${fmt}`;
      const filename = match?.[1] ?? fallbackName;

      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 5000);

      setExportedFmt(fmt);
      window.setTimeout(() => {
        setExportedFmt((prev) => (prev === fmt ? null : prev));
      }, 1800);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : `Failed to export .${fmt}`);
    } finally {
      setExportingFmt(null);
    }
  };

  const progressPct = telemetry
    ? Math.round(Math.min(1, Math.max(0, telemetry.progress)) * 100)
    : twin
      ? 100
      : 0;
  const phaseLabel = telemetry?.phase ?? (isScanning ? 'scanning' : twin ? 'complete' : 'idle');
  const sample = sensorSample(telemetry);
  const flip = twin ? flipStatus(twin.physics_com) : null;
  const flipColor = flip === 'Pass'
    ? 'text-emerald-400' : flip === 'Fail' ? 'text-rose-300' : 'text-amber-300';
  const dipole = twin?.magnetic_xray.dipole;
  const activeFriction = twin?.physics_com.active_friction;

  useEffect(() => {
    setExportedFmt(null);
    setExportError(null);
  }, [twin?.scan_id]);

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface-900">
      {/* Inspector Header */}
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-surface-700 px-3">
        <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-zinc-300">
          Property Inspector
        </span>
        <span className="font-mono text-[10px] uppercase tabular-nums text-zinc-500">
          {phaseLabel} · {progressPct}%
        </span>
      </div>

      {/* Slim 2px Pipeline Progress Bar */}
      <div className="h-[2px] w-full shrink-0 bg-surface-800">
        <div
          className={`h-full transition-all duration-150 ${
            progressPct === 100 && !isScanning ? 'bg-emerald-400/80' : 'bg-sky-400'
          }`}
          style={{ width: `${progressPct}%` }}
        />
      </div>

      {/* Scrollable Property Tables */}
      <div className="min-h-0 flex-1 divide-y divide-surface-700 overflow-y-auto">
        {/* Section 1: Hardware Acquisition */}
        <section>
          <div className="flex items-center justify-between bg-surface-950/60 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            <span>Hardware Interface</span>
            <span
              className={
                activeHardwareMode === 'serial' && hardwareStatus?.connected
                  ? 'text-emerald-400'
                  : hardwareFallbackUsed
                    ? 'text-amber-300'
                    : 'text-zinc-500'
              }
            >
              {!hardwareStatus ? 'UNKNOWN'
                : activeHardwareMode === 'serial'
                  ? hardwareStatus.connected ? 'CONNECTED' : 'DISCONNECTED'
                  : hardwareFallbackUsed ? 'FALLBACK' : 'SIMULATED'}
            </span>
          </div>

          <div className="space-y-2 p-2.5">
            <div className="grid grid-cols-2 border border-surface-700 bg-surface-950">
              <button
                type="button"
                data-hw-mode="mock"
                disabled={hwLocked}
                onClick={handleSelectMock}
                className={`py-1 font-mono text-[10px] font-medium uppercase tracking-wide transition-colors ${
                  activeHardwareMode === 'mock' && !serialPanelOpen
                    ? 'bg-surface-800 text-zinc-100'
                    : 'text-zinc-500 hover:text-zinc-300'
                } disabled:opacity-50`}
              >
                MOCK
              </button>
              <button
                type="button"
                data-hw-mode="serial"
                disabled={hwLocked}
                onClick={handleSelectSerial}
                className={`border-l border-surface-700 py-1 font-mono text-[10px] font-medium uppercase tracking-wide transition-colors ${
                  activeHardwareMode === 'serial'
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : serialPanelOpen
                      ? 'bg-amber-500/10 text-amber-300'
                      : 'text-zinc-500 hover:text-zinc-300'
                } disabled:opacity-50`}
              >
                ESP32 SERIAL
              </button>
            </div>

            {/* Mobile-only surface selector fallback */}
            <div className="grid grid-cols-3 border border-surface-700 bg-surface-950 sm:hidden">
              {SURFACES.map((s, idx) => (
                <button
                  key={s.id}
                  type="button"
                  disabled={hwLocked}
                  onClick={() => onSelectSurface(s.id)}
                  className={`py-1 font-mono text-[10px] uppercase ${
                    idx > 0 ? 'border-l border-surface-700' : ''
                  } ${
                    selectedSurface === s.id
                      ? 'bg-surface-800 text-zinc-100'
                      : 'text-zinc-500'
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>

            {(serialPanelOpen || activeHardwareMode === 'serial') && (
              <div className="flex items-center gap-1">
                <select
                  aria-label="ESP32 Serial Port"
                  value={selectedPort}
                  onChange={(e) => setSelectedPort(e.target.value)}
                  disabled={hwLocked || hardwareStatus?.connected}
                  className="h-7 min-w-0 flex-1 border border-surface-700 bg-surface-950 px-2 font-mono text-[10px] text-zinc-200 outline-none focus:border-zinc-500 disabled:opacity-50"
                >
                  {hardwareStatus?.connected && hardwareStatus.active_port ? (
                    <option value={hardwareStatus.active_port}>{hardwareStatus.active_port}</option>
                  ) : availablePorts.length === 0 ? (
                    <option value="">No USB-CDC port detected</option>
                  ) : (
                    availablePorts.map((p) => (
                      <option key={p.device} value={p.device}>
                        {p.device} — {p.description}
                      </option>
                    ))
                  )}
                </select>
                {selectedPort && !hardwareStatus?.connected && (
                  <button
                    type="button"
                    onClick={() => onSwitchHardwareMode('serial', selectedPort)}
                    disabled={hwLocked}
                    className="h-7 shrink-0 border border-surface-700 bg-surface-800 px-2 font-mono text-[10px] uppercase text-zinc-200 hover:bg-surface-700 disabled:opacity-50"
                  >
                    Connect
                  </button>
                )}
                <button
                  type="button"
                  onClick={onRefreshPorts}
                  disabled={hwLocked}
                  title="Refresh serial ports"
                  aria-label="Refresh serial ports"
                  className="inline-flex h-7 w-7 shrink-0 items-center justify-center border border-surface-700 bg-surface-950 text-zinc-400 hover:text-zinc-200 disabled:opacity-50"
                >
                  <RefreshCw
                    className={`h-3 w-3 ${isSwitchingHardware ? 'animate-spin' : ''}`}
                  />
                </button>
              </div>
            )}

            {activeHardwareMode === 'serial' && hardwareStatus?.connected && (
              <button
                type="button"
                data-hw-calibrate="true"
                onClick={onCalibrateEmptyTable}
                disabled={hwLocked}
                className={`flex w-full items-center justify-between border px-2 py-1.5 font-mono text-[10px] uppercase tracking-wide transition-colors disabled:opacity-50 ${
                  hardwareStatus.calibrated
                    ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/15'
                    : 'border-amber-500/40 bg-amber-500/10 text-amber-200 hover:bg-amber-500/15'
                }`}
              >
                <span>
                  {isCalibratingHardware
                    ? 'Calibrating Empty Table...'
                    : hardwareStatus.calibrated
                      ? 'Phase 0 Calibrated (Re-Zero)'
                      : 'Zero Empty Table (Phase 0)'}
                </span>
                {isCalibratingHardware ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : hardwareStatus.calibrated ? (
                  <Check className="h-3 w-3 text-emerald-400" />
                ) : null}
              </button>
            )}

            {activeHardwareMode === 'serial' && hardwareStatus?.connected && (
              <p className="font-mono text-[10px] text-amber-300">
                Zero the empty table first. Calibration moves the motors.
                Secure the object before the 32° scan. USB STOP can interrupt motion, but its timing
                is not guaranteed. Keep the independent emergency stop accessible.
              </p>
            )}
            {hardwareMessage && (
              <div
                className={`flex items-start gap-1.5 border-l-2 pl-2 font-mono text-[10px] leading-snug ${
                  hardwareFallbackUsed
                    ? 'border-amber-400 text-amber-200'
                    : activeHardwareMode === 'serial' && hardwareStatus?.connected
                      ? 'border-emerald-400 text-emerald-300'
                      : 'border-zinc-600 text-zinc-400'
                }`}
              >
                {hardwareFallbackUsed && (
                  <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-amber-400" />
                )}
                <span className="min-w-0 break-words">{hardwareMessage}</span>
              </div>
            )}
          </div>
        </section>

        {/* Section 2: Live Sensors Property Table */}
        <section>
          <div className="bg-surface-950/60 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            {activeHardwareMode === 'mock' ? 'Simulated telemetry' : 'Scan telemetry'}
          </div>
          {sample ? (
            <div className="divide-y divide-surface-800/80">
              <PropRow label="Load sum" value={`${sample.load_cells_g.reduce((a, b) => a + b).toFixed(1)} g`} />
              <PropRow
                label="LC1 / LC2 / LC3"
                value={`${sample.load_cells_g.map((value) => value.toFixed(1)).join(' / ')} g`}
                valueClass="text-zinc-300"
              />
              <PropRow
                label="Tilt θ · Rot φ"
                value={`${sample.tilt_deg.toFixed(1)}° · ${sample.rotation_deg.toFixed(1)}°`}
              />
              <PropRow
                label={sample.phase === 'magnetic_xray' ? 'Sensor height' : 'Z-rail position'}
                value={`${sample.z_mm.toFixed(1)} mm`}
              />
              <PropRow
                label={sample.phase === 'magnetic_xray' ? 'Body |ΔB|' : 'Lab |B|'}
                value={`${Math.hypot(...sample.mag_uT).toFixed(1)} µT`}
                valueClass="text-rose-300"
              />
              <PropRow
                label="Field [X, Y, Z]"
                value={`${sample.mag_uT.map((value) => value.toFixed(1)).join(', ')} µT`}
                valueClass="text-zinc-400"
              />
            </div>
          ) : (
            <div className="px-3 py-2 font-mono text-[11px] text-zinc-400">No live sample</div>
          )}
        </section>

        {/* Section 3: Metrology & Physics Properties */}
        <section>
          <div className="flex items-center justify-between bg-surface-950/60 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            <span>Metrology Properties</span>
            {flip && <span className={flipColor}>CoM flip · {flip}</span>}
          </div>

          {twin ? (
            <div className="divide-y divide-surface-800/80">
              <PropRow label="Mass" value={`${(twin.physics_com.mass_kg * 1000).toFixed(1)} g`} />
              <PropRow
                label="CoM [X, Y, Z]"
                value={`[${twin.physics_com.com_m.map((v) => (v * 1000).toFixed(1)).join(', ')}] mm`}
                valueClass="text-amber-300"
              />
              <PropRow
                label="CoM Cross-Val"
                value={twin.physics_com.cross_validation_error_mm == null
                  ? 'No flip sample' : `${twin.physics_com.cross_validation_error_mm.toFixed(2)} mm`}
                valueClass={flipColor}
              />
              <PropRow
                label="Tilt Fit R²"
                value={twin.physics_com.tilt_regression_r2.toFixed(4)}
              />
              <PropRow
                label="Dipole Pos"
                value={dipole ? `[${dipole.position_m.map((v) => (v * 1000).toFixed(1)).join(', ')}] mm` : 'No reliable fit'}
                valueClass="text-rose-300"
              />
              <PropRow
                label="Dipole Err / R²"
                value={dipole ? `${
                  dipole.position_error_mm != null
                    ? `${dipole.position_error_mm.toFixed(2)} mm`
                    : 'N/A'
                } · ${dipole.r2.toFixed(3)}` : '—'}
                valueClass="text-zinc-300"
              />
              {activeFriction && (
                <PropRow
                  label={`Model μ (${activeFriction.surface})`}
                  value={`μs ${activeFriction.mu_s.toFixed(2)} / μk ${activeFriction.mu_k.toFixed(2)}`}
                />
              )}
              <PropRow
                label="Soft-finger grasp"
                value={
                  twin.grasp_synthesis.best_grasp?.force_closure
                    ? `Candidate · ${(twin.grasp_synthesis.best_grasp.width_m * 1000).toFixed(1)} mm`
                    : 'NONE'
                }
                valueClass={
                  twin.grasp_synthesis.best_grasp?.force_closure
                    ? 'text-emerald-400'
                    : 'text-zinc-500'
                }
              />
              {twin.coacd_collision && (
                <PropRow
                  label="CoACD Collision"
                  value={`${twin.coacd_collision.hull_count}h · ${twin.coacd_collision.total_volume_cm3.toFixed(1)} cm³`}
                  valueClass="text-violet-300"
                />
              )}
              {twin.sim2real && (
                <PropRow
                  label={`Synthetic slide (${twin.sim2real.surface})`}
                  value={twin.sim2real.slipped ? `${twin.sim2real.rmse_mm.toFixed(2)} mm RMSE` : 'No fit · no slip'}
                  valueClass={twin.sim2real.slipped ? 'text-zinc-200' : 'text-amber-300'}
                />
              )}
            </div>
          ) : (
            <div className="px-3 py-4 font-mono text-[11px] text-zinc-500">
              No twin dataset loaded.
            </div>
          )}
        </section>
      </div>

      {/* Docked Bottom Export Bar */}
      <div className="shrink-0 border-t border-surface-700 bg-surface-950/90 p-2.5">
        <div className="mb-1.5 flex items-center justify-between font-mono text-[10px] uppercase tracking-wider text-zinc-500">
          <span>Export Digital Twin</span>
          <span className="truncate text-zinc-400">{twin ? twin.profile_id : selectedProfile}</span>
        </div>
        <div className="grid grid-cols-3 border border-surface-700 bg-surface-900">
          {EXPORT_FORMATS.map(({ fmt, label, desc }, idx) => {
            const busy = exportingFmt === fmt;
            const done = exportedFmt === fmt;
            return (
              <button
                key={fmt}
                type="button"
                disabled={exportLocked}
                onClick={() => void handleExport(fmt)}
                data-export={fmt}
                className={`flex flex-col items-center justify-center py-1.5 text-center transition-colors hover:bg-surface-800 disabled:cursor-not-allowed disabled:opacity-40 ${
                  idx > 0 ? 'border-l border-surface-700' : ''
                }`}
              >
                <span className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-zinc-100">
                  {busy ? (
                    <Loader2 className="h-3 w-3 animate-spin text-zinc-300" />
                  ) : done ? (
                    <Check className="h-3 w-3 text-emerald-400" />
                  ) : (
                    <Download className="h-3 w-3 text-zinc-400" />
                  )}
                  {label}
                </span>
                <span className="font-mono text-[9px] text-zinc-500">{desc}</span>
              </button>
            );
          })}
        </div>
        {twin?.coacd_collision && (
          <div className="mt-1 flex flex-wrap gap-2 font-mono text-[10px] text-zinc-400">
            URDF also needs GLB and
            {twin.coacd_collision.hulls.map(({ index }) => (
              <button
                type="button"
                key={index}
                disabled={exportLocked}
                onClick={() => void handleExport(`hull/${index}.stl`)}
                className="text-sky-300 underline disabled:opacity-40"
              >
                Hull {index} STL
              </button>
            ))}
          </div>
        )}
        {exportError && (
          <div role="alert" className="mt-1.5 border-l-2 border-rose-400 pl-2 font-mono text-[10px] text-rose-300">
            {exportError}
          </div>
        )}
      </div>
    </div>
  );
}
