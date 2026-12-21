import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Download,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import type {
  DigitalTwinResult,
  ExportFormat,
  HardwareMode,
  HardwareStatusResponse,
  ProfileInfo,
  SurfaceType,
  TelemetryFrame,
} from '../types/twin';

interface TelemetryPanelProps {
  profiles: ProfileInfo[];
  selectedProfile: string;
  selectedSurface: SurfaceType;
  onSelectProfile: (profileId: string) => void;
  onSelectSurface: (surface: SurfaceType) => void;
  onRunScan: () => void;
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
  const activeHardwareMode: HardwareMode = hardwareStatus?.mode ?? 'mock';

  useEffect(() => {
    if (hardwareStatus?.active_port) {
      setSelectedPort(hardwareStatus.active_port);
    } else if (
      availablePorts.length > 0 &&
      (!selectedPort || !availablePorts.some((p) => p.device === selectedPort))
    ) {
      setSelectedPort(availablePorts[0].device);
    } else if (availablePorts.length === 0 && !hardwareStatus?.active_port && selectedPort) {
      setSelectedPort('');
    }
  }, [hardwareStatus?.active_port, availablePorts, selectedPort]);

  const hwLocked = isScanning || isSwitchingHardware || isCalibratingHardware;

  const handleSelectMock = () => {
    setSerialPanelOpen(false);
    onSwitchHardwareMode('mock', null);
  };

  const handleSelectSerial = () => {
    setSerialPanelOpen(true);
    const portToUse = selectedPort || availablePorts[0]?.device || null;
    onSwitchHardwareMode('serial', portToUse);
  };

  const handleExport = async (fmt: ExportFormat) => {
    setExportingFmt(fmt);
    setExportError(null);
    try {
      const res = await fetch(getExportUrl(fmt));
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} exporting .${fmt}`);
      }
      const blob = await res.blob();
      const cd = res.headers.get('content-disposition');
      const match = cd?.match(/filename="?([^"]+)"?/i);
      const filename = match?.[1] ?? `${twin?.profile_id ?? selectedProfile}.${fmt}`;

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
  const phaseLabel = telemetry?.phase ?? (twin ? 'complete' : 'idle');
  const loadCells = telemetry?.load_cells_g ?? (
    twin
      ? [
          (twin.physics_com.mass_kg * 1000) / 3,
          (twin.physics_com.mass_kg * 1000) / 3,
          (twin.physics_com.mass_kg * 1000) / 3,
        ]
      : [0, 0, 0]
  );
  const totalLoadG = loadCells[0] + loadCells[1] + loadCells[2];
  const magVec = telemetry?.mag_uT ?? [0, 0, 0];
  const magNorm = Math.hypot(magVec[0], magVec[1], magVec[2]);
  const activeFriction = twin
    ? twin.physics_com.surface_friction[selectedSurface] ?? twin.physics_com.active_friction
    : null;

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
              {activeHardwareMode === 'serial' && hardwareStatus?.connected
                ? 'CONNECTED'
                : hardwareFallbackUsed
                  ? 'FALLBACK'
                  : 'SIMULATED'}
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
                  disabled={isScanning || isCalibratingHardware}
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
                  onChange={(e) => {
                    const nextPort = e.target.value;
                    setSelectedPort(nextPort);
                    if (nextPort) {
                      onSwitchHardwareMode('serial', nextPort);
                    }
                  }}
                  disabled={hwLocked}
                  className="h-7 min-w-0 flex-1 border border-surface-700 bg-surface-950 px-2 font-mono text-[10px] text-zinc-200 outline-none focus:border-zinc-500 disabled:opacity-50"
                >
                  {availablePorts.length === 0 ? (
                    <option value="">No USB-CDC port detected</option>
                  ) : (
                    availablePorts.map((p) => (
                      <option key={p.device} value={p.device}>
                        {p.device} — {p.description}
                      </option>
                    ))
                  )}
                </select>
                {selectedPort && (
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
                disabled={isScanning || isSwitchingHardware || isCalibratingHardware}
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
            Live Sensors
          </div>
          <div className="divide-y divide-surface-800/80">
            <PropRow label="Load Sum (3×HX711)" value={`${totalLoadG.toFixed(1)} g`} />
            <PropRow
              label="LC1 / LC2 / LC3"
              value={`${loadCells[0].toFixed(1)} / ${loadCells[1].toFixed(1)} / ${loadCells[2].toFixed(1)} g`}
              valueClass="text-zinc-300"
            />
            <PropRow
              label="Tilt θ · Rot φ"
              value={`${(telemetry?.tilt_deg ?? 0).toFixed(1)}° · ${(telemetry?.rotation_deg ?? 0).toFixed(0)}°`}
            />
            <PropRow
              label="Z-Rail Height"
              value={`${(telemetry?.z_mm ?? 0).toFixed(1)} mm`}
            />
            <PropRow
              label="MMC5983MA |ΔB|"
              value={`${magNorm.toFixed(1)} µT`}
              valueClass="text-rose-300"
            />
            <PropRow
              label="Field [Bx, By, Bz]"
              value={`${magVec[0].toFixed(1)}, ${magVec[1].toFixed(1)}, ${magVec[2].toFixed(1)}`}
              valueClass="text-zinc-400"
            />
          </div>
        </section>

        {/* Section 3: Metrology & Physics Properties */}
        <section>
          <div className="flex items-center justify-between bg-surface-950/60 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            <span>Metrology Properties</span>
            {twin && (
              <span
                className={`inline-flex items-center gap-1 ${
                  twin.physics_com.passed_validation ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    twin.physics_com.passed_validation ? 'bg-emerald-400' : 'bg-rose-400'
                  }`}
                />
                {twin.physics_com.passed_validation ? 'PASS' : 'FAIL'}
              </span>
            )}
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
                value={`${twin.physics_com.cross_validation_error_mm.toFixed(2)} mm`}
                valueClass={
                  twin.physics_com.passed_validation ? 'text-emerald-400' : 'text-rose-300'
                }
              />
              <PropRow
                label="Tilt Fit R²"
                value={twin.physics_com.tilt_regression_r2.toFixed(4)}
              />
              <PropRow
                label="Dipole Pos"
                value={`[${twin.magnetic_xray.dipole.position_m.map((v) => (v * 1000).toFixed(1)).join(', ')}] mm`}
                valueClass="text-rose-300"
              />
              <PropRow
                label="Dipole Err / R²"
                value={`${
                  twin.magnetic_xray.dipole.position_error_mm != null
                    ? `${twin.magnetic_xray.dipole.position_error_mm.toFixed(2)} mm`
                    : 'N/A'
                } · ${twin.magnetic_xray.dipole.r2.toFixed(3)}`}
                valueClass="text-zinc-300"
              />
              {activeFriction && (
                <PropRow
                  label={`Friction (${selectedSurface})`}
                  value={`μs ${activeFriction.mu_s.toFixed(2)} / μk ${activeFriction.mu_k.toFixed(2)}`}
                />
              )}
              <PropRow
                label="Grasp Force-Closure"
                value={
                  twin.grasp_synthesis.best_grasp?.force_closure
                    ? `VALID · ${(twin.grasp_synthesis.best_grasp.width_m * 1000).toFixed(1)} mm`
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
                  label={`Sim2Real (${twin.sim2real.surface})`}
                  value={`${twin.sim2real.rmse_mm.toFixed(2)} mm RMSE`}
                  valueClass="text-emerald-400"
                />
              )}
              {twin.surface !== selectedSurface && (
                <div className="border-l-2 border-amber-400 bg-amber-500/5 px-3 py-1.5 font-mono text-[10px] text-amber-200">
                  Surface changed to {selectedSurface.toUpperCase()} — run scan to recalibrate Sim2Real & MJCF.
                </div>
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
                disabled={!twin || isScanning || isCalibratingHardware || exportingFmt !== null}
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
        {exportError && (
          <div className="mt-1.5 border-l-2 border-rose-400 pl-2 font-mono text-[10px] text-rose-300">
            {exportError}
          </div>
        )}
      </div>
    </div>
  );
}
