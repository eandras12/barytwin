import { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Check,
  CheckCircle2,
  Compass,
  Download,
  Loader2,
  Magnet,
  Play,
  RefreshCw,
  Scale,
  ShieldAlert,
  Usb,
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
  onRefreshPorts: () => void;
  onSwitchHardwareMode: (mode: HardwareMode, port?: string | null) => void;
}

const EXPORT_FORMATS: Array<{ fmt: ExportFormat; label: string; desc: string }> = [
  { fmt: 'urdf', label: 'URDF', desc: 'ROS / Isaac' },
  { fmt: 'mjcf', label: 'MJCF', desc: 'MuJoCo XML' },
  { fmt: 'glb', label: 'GLB', desc: 'glTF 2.0 3D' },
];

const SURFACES: Array<{ id: SurfaceType; label: string; desc: string }> = [
  { id: 'acrylic', label: 'Acrylic', desc: 'Low friction' },
  { id: 'fabric', label: 'Fabric', desc: 'Medium friction' },
  { id: 'silicone', label: 'Silicone', desc: 'Robot pad' },
];

export function TelemetryPanel({
  profiles,
  selectedProfile,
  selectedSurface,
  onSelectProfile,
  onSelectSurface,
  onRunScan,
  isScanning,
  telemetry,
  twin,
  getExportUrl,
  hardwareStatus,
  hardwareMessage,
  hardwareFallbackUsed,
  isSwitchingHardware,
  onRefreshPorts,
  onSwitchHardwareMode,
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
    } else if (!selectedPort && availablePorts.length > 0) {
      setSelectedPort(availablePorts[0].device);
    }
  }, [hardwareStatus?.active_port, availablePorts, selectedPort]);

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
      // Delay revocation so Safari/WebKit finishes reading the blob stream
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
  const progressPct = telemetry ? Math.round(Math.min(1, Math.max(0, telemetry.progress)) * 100) : twin ? 100 : 0;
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

  return (
    <aside className="flex flex-col gap-3 rounded-xl border border-surface-700/80 bg-surface-900/90 p-4">
      {/* Scanner Controls */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-semibold tracking-wide text-slate-100 uppercase">
            Live Scanner Telemetry
          </h2>
        </div>
        <span className="rounded-md border border-surface-700 bg-surface-850 px-2 py-0.5 font-mono text-[11px] uppercase text-cyan-300">
          {phaseLabel}
        </span>
      </div>

      {/* Hardware Mode Switcher (MOCK / ESP32 SERIAL) */}
      <div className="space-y-2 rounded-lg border border-surface-700/70 bg-surface-850/70 p-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            <Usb className="h-3.5 w-3.5 text-cyan-400" />
            <span>Hardware Mode</span>
          </div>
          <span
            className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
              activeHardwareMode === 'serial' && hardwareStatus?.connected
                ? 'bg-emerald-500/15 text-emerald-300'
                : hardwareFallbackUsed
                  ? 'bg-amber-500/15 text-amber-200'
                  : 'bg-surface-900 text-slate-300'
            }`}
          >
            {activeHardwareMode === 'serial' && hardwareStatus?.connected
              ? 'ESP32 LIVE'
              : hardwareFallbackUsed
                ? 'MOCK FALLBACK'
                : 'MOCK SIM'}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          <button
            type="button"
            data-hw-mode="mock"
            disabled={isScanning || isSwitchingHardware}
            onClick={handleSelectMock}
            className={`rounded-md border px-2.5 py-1.5 font-mono text-[11px] font-semibold uppercase transition ${
              activeHardwareMode === 'mock' && !serialPanelOpen
                ? 'border-cyan-400/70 bg-cyan-500/15 text-cyan-200'
                : activeHardwareMode === 'mock'
                  ? 'border-cyan-400/40 bg-cyan-500/10 text-cyan-200'
                  : 'border-surface-700 bg-surface-900 text-slate-400 hover:border-slate-500 hover:text-slate-200'
            } disabled:opacity-50`}
          >
            MOCK
          </button>
          <button
            type="button"
            data-hw-mode="serial"
            disabled={isScanning || isSwitchingHardware}
            onClick={handleSelectSerial}
            className={`rounded-md border px-2.5 py-1.5 font-mono text-[11px] font-semibold uppercase transition ${
              activeHardwareMode === 'serial'
                ? 'border-emerald-400/70 bg-emerald-500/15 text-emerald-200'
                : serialPanelOpen
                  ? 'border-amber-400/60 bg-amber-500/10 text-amber-200'
                  : 'border-surface-700 bg-surface-900 text-slate-400 hover:border-slate-500 hover:text-slate-200'
            } disabled:opacity-50`}
          >
            ESP32 SERIAL
          </button>
        </div>

        {(serialPanelOpen || activeHardwareMode === 'serial') && (
          <div className="flex items-center gap-1.5">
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
              disabled={isScanning || isSwitchingHardware}
              className="min-w-0 flex-1 rounded-md border border-surface-700 bg-surface-900 px-2 py-1.5 font-mono text-[11px] text-slate-200 outline-none transition focus:border-cyan-400 disabled:opacity-50"
            >
              {availablePorts.length === 0 ? (
                <option value="">No ESP32 USB-CDC port detected</option>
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
                disabled={isScanning || isSwitchingHardware}
                className="shrink-0 rounded-md border border-emerald-400/50 bg-emerald-500/15 px-2 py-1.5 font-mono text-[10px] font-semibold uppercase text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-50"
              >
                Connect
              </button>
            )}
            <button
              type="button"
              onClick={onRefreshPorts}
              disabled={isScanning || isSwitchingHardware}
              title="Refresh serial ports"
              aria-label="Refresh serial ports"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-surface-700 bg-surface-900 text-slate-300 transition hover:border-cyan-400/60 hover:text-cyan-200 disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isSwitchingHardware ? 'animate-spin' : ''}`}
              />
            </button>
          </div>
        )}

        {hardwareMessage && (
          <div
            className={`flex items-start gap-1.5 rounded-md border px-2 py-1.5 font-mono text-[10px] leading-snug ${
              hardwareFallbackUsed
                ? 'border-amber-500/40 bg-amber-500/10 text-amber-200'
                : activeHardwareMode === 'serial' && hardwareStatus?.connected
                  ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-200'
                  : 'border-surface-700 bg-surface-900/90 text-slate-300'
            }`}
          >
            {hardwareFallbackUsed && (
              <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-amber-400" />
            )}
            <span className="min-w-0 break-words">{hardwareMessage}</span>
          </div>
        )}
      </div>

      {/* Profile Selector */}
      <div className="space-y-1.5">
        <label
          htmlFor="profile-select"
          className="block text-[11px] font-medium uppercase tracking-wider text-slate-400"
        >
          Target Profile
        </label>
        <select
          id="profile-select"
          value={selectedProfile}
          onChange={(e) => onSelectProfile(e.target.value)}
          disabled={isScanning}
          className="w-full rounded-lg border border-surface-700 bg-surface-850 px-3 py-2 text-xs font-medium text-slate-100 outline-none transition focus:border-cyan-400 disabled:opacity-50"
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </div>

      {/* Surface Insert Selector */}
      <div className="space-y-1.5">
        <span className="block text-[11px] font-medium uppercase tracking-wider text-slate-400">
          Friction Pad Insert
        </span>
        <div className="grid grid-cols-3 gap-1.5">
          {SURFACES.map((s) => {
            const active = selectedSurface === s.id;
            return (
              <button
                key={s.id}
                type="button"
                disabled={isScanning}
                onClick={() => onSelectSurface(s.id)}
                className={`rounded-lg border px-2 py-1.5 text-center transition ${
                  active
                    ? 'border-cyan-400/70 bg-cyan-500/15 text-cyan-200'
                    : 'border-surface-700 bg-surface-850 text-slate-400 hover:border-slate-500 hover:text-slate-200'
                } disabled:opacity-50`}
              >
                <div className="text-xs font-semibold">{s.label}</div>
                <div className="text-[10px] opacity-75">{s.desc}</div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Run Scan Button */}
      <button
        type="button"
        onClick={onRunScan}
        disabled={isScanning}
        className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-slate-950 shadow-[0_0_16px_rgba(34,211,238,0.3)] transition hover:bg-cyan-400 active:scale-[0.99] disabled:cursor-not-allowed disabled:bg-cyan-500/40 disabled:text-slate-300"
      >
        <Play className={`h-3.5 w-3.5 fill-current ${isScanning ? 'animate-pulse' : ''}`} />
        {isScanning ? `Scanning (${progressPct}%)...` : 'Run Live Scan'}
      </button>

      {/* Progress Bar */}
      <div className="space-y-1">
        <div className="flex items-center justify-between font-mono text-[11px] text-slate-400">
          <span>PIPELINE PROGRESS</span>
          <span className="text-cyan-300">{progressPct}%</span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full bg-surface-800">
          <div
            className="h-full rounded-full bg-gradient-to-r from-cyan-500 via-sky-400 to-emerald-400 transition-all duration-150"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </div>

      {/* 3x HX711 Load Cells */}
      <div className="rounded-lg border border-surface-700/70 bg-surface-850/70 p-3">
        <div className="mb-2 flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            <Scale className="h-3.5 w-3.5 text-amber-400" />
            <span>3× HX711 Load Cells</span>
          </div>
          <span className="font-mono text-xs text-amber-300">
            Σ {totalLoadG.toFixed(1)} g
          </span>
        </div>
        <div className="grid grid-cols-3 gap-2">
          {loadCells.map((val, idx) => (
            <div
              key={idx}
              className="rounded-md border border-surface-700/60 bg-surface-900/80 px-2 py-1.5 text-center"
            >
              <div className="text-[10px] font-mono text-slate-400">LC{idx + 1}</div>
              <div className="font-mono text-xs font-semibold text-slate-100">
                {val.toFixed(1)}g
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Motion & IMU Telemetry */}
      <div className="rounded-lg border border-surface-700/70 bg-surface-850/70 p-3">
        <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
          <Compass className="h-3.5 w-3.5 text-cyan-400" />
          <span>Kinematics & IMU</span>
        </div>
        <div className="grid grid-cols-3 gap-2 font-mono text-xs">
          <div className="rounded-md bg-surface-900/80 px-2 py-1.5">
            <div className="text-[10px] text-slate-400">TILT θ</div>
            <div className="font-semibold text-slate-100">
              {(telemetry?.tilt_deg ?? 0).toFixed(1)}°
            </div>
          </div>
          <div className="rounded-md bg-surface-900/80 px-2 py-1.5">
            <div className="text-[10px] text-slate-400">ROT φ</div>
            <div className="font-semibold text-slate-100">
              {(telemetry?.rotation_deg ?? 0).toFixed(0)}°
            </div>
          </div>
          <div className="rounded-md bg-surface-900/80 px-2 py-1.5">
            <div className="text-[10px] text-slate-400">Z-RAIL</div>
            <div className="font-semibold text-slate-100">
              {(telemetry?.z_mm ?? 0).toFixed(1)} mm
            </div>
          </div>
        </div>
      </div>

      {/* MMC5983MA Magnetometer */}
      <div className="rounded-lg border border-surface-700/70 bg-surface-850/70 p-3">
        <div className="mb-2 flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            <Magnet className="h-3.5 w-3.5 text-rose-400" />
            <span>MMC5983MA Field</span>
          </div>
          <span className="font-mono text-xs text-rose-300">
            |ΔB| {magNorm.toFixed(1)} µT
          </span>
        </div>
        <div className="grid grid-cols-3 gap-2 font-mono text-xs">
          {(['Bx', 'By', 'Bz'] as const).map((axis, idx) => (
            <div key={axis} className="rounded-md bg-surface-900/80 px-2 py-1 text-center">
              <span className="text-[10px] text-slate-400">{axis} </span>
              <span className="font-semibold text-slate-200">{magVec[idx].toFixed(1)}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Digital Twin Physics Summary Card */}
      {twin && (
        <div className="space-y-2 rounded-lg border border-surface-700/70 bg-surface-850/70 p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
              Twin Verification
            </span>
            {twin.physics_com.passed_validation ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-300">
                <CheckCircle2 className="h-3 w-3" />
                CoM PASS ({twin.physics_com.cross_validation_error_mm.toFixed(2)} mm)
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-rose-300">
                <ShieldAlert className="h-3 w-3" />
                CoM FAIL ({twin.physics_com.cross_validation_error_mm.toFixed(2)} mm)
              </span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px]">
            <div className="flex justify-between text-slate-400">
              <span>Mass</span>
              <span className="text-slate-100">{(twin.physics_com.mass_kg * 1000).toFixed(1)} g</span>
            </div>
            <div className="flex justify-between text-slate-400">
              <span>Tilt R²</span>
              <span className="text-slate-100">{twin.physics_com.tilt_regression_r2.toFixed(4)}</span>
            </div>
            <div className="flex justify-between text-slate-400">
              <span>Dipole Err</span>
              <span className="text-rose-300">
                {twin.magnetic_xray.dipole.position_error_mm != null
                  ? `${twin.magnetic_xray.dipole.position_error_mm.toFixed(2)} mm`
                  : 'N/A'}
              </span>
            </div>
            <div className="flex justify-between text-slate-400">
              <span>Dipole R²</span>
              <span className="text-rose-300">{twin.magnetic_xray.dipole.r2.toFixed(3)}</span>
            </div>
            <div className="flex justify-between gap-2 text-slate-400">
              <span className="whitespace-nowrap">μs / μk</span>
              <span className="whitespace-nowrap text-cyan-300">
                {(twin.physics_com.surface_friction[selectedSurface] ?? twin.physics_com.active_friction).mu_s.toFixed(2)} /{' '}
                {(twin.physics_com.surface_friction[selectedSurface] ?? twin.physics_com.active_friction).mu_k.toFixed(2)}
              </span>
            </div>
            <div className="flex justify-between text-slate-400">
              <span>Grasp FC</span>
              <span className="text-emerald-300">
                {twin.grasp_synthesis.best_grasp?.force_closure ? 'VALID' : 'NONE'}
              </span>
            </div>
            {twin.coacd_collision && (
              <div className="flex justify-between text-slate-400">
                <span>CoACD Hulls</span>
                <span className="text-violet-300">{twin.coacd_collision.hull_count}</span>
              </div>
            )}
            {twin.sim2real && (
              <div className="flex justify-between gap-2 text-slate-400">
                <span className="whitespace-nowrap">Sim2Real ({twin.sim2real.surface})</span>
                <span className="whitespace-nowrap text-emerald-300">{twin.sim2real.rmse_mm.toFixed(2)} mm</span>
              </div>
            )}
          </div>
          {twin.surface !== selectedSurface && (
            <div className="rounded border border-amber-500/35 bg-amber-500/10 px-2 py-1 font-mono text-[10px] text-amber-200">
              Surface changed to <span className="font-semibold uppercase">{selectedSurface}</span> — run scan to recalibrate Sim2Real & MJCF export.
            </div>
          )}
        </div>
      )}

      {/* Digital Twin Export Section */}
      <div className="space-y-2 rounded-lg border border-surface-700/70 bg-surface-850/70 p-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            <Download className="h-3.5 w-3.5 text-violet-400" />
            <span>Digital Twin Export</span>
          </div>
          <span className="font-mono text-[10px] text-slate-400">
            {twin ? twin.profile_id : selectedProfile}
          </span>
        </div>
        <div className="grid grid-cols-3 gap-1.5">
          {EXPORT_FORMATS.map(({ fmt, label, desc }) => {
            const busy = exportingFmt === fmt;
            const done = exportedFmt === fmt;
            return (
              <button
                key={fmt}
                type="button"
                disabled={!twin || isScanning || exportingFmt !== null}
                onClick={() => void handleExport(fmt)}
                data-export={fmt}
                className="flex flex-col items-center justify-center gap-0.5 rounded-lg border border-surface-700 bg-surface-900/90 px-2 py-2 text-center transition hover:border-violet-400/70 hover:bg-violet-500/10 hover:text-violet-200 disabled:cursor-not-allowed disabled:opacity-45"
              >
                <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-100">
                  {busy ? (
                    <Loader2 className="h-3 w-3 animate-spin text-violet-400" />
                  ) : done ? (
                    <Check className="h-3 w-3 text-emerald-400" />
                  ) : (
                    <Download className="h-3 w-3 text-violet-400" />
                  )}
                  {label}
                </span>
                <span className="font-mono text-[9px] text-slate-400">{desc}</span>
              </button>
            );
          })}
        </div>
        {exportError && (
          <div className="rounded border border-rose-500/40 bg-rose-500/10 px-2 py-1 font-mono text-[10px] text-rose-300">
            {exportError}
          </div>
        )}
      </div>
    </aside>
  );
}
