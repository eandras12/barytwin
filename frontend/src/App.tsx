import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Box,
  ClipboardCheck,
  Crosshair,
  Gauge,
  Play,
  RefreshCw,
} from 'lucide-react';
import { AiInspectorCard } from './components/AiInspectorCard';
import { FrictionLab } from './components/FrictionLab';
import { LayerSwitcher } from './components/LayerSwitcher';
import { TelemetryPanel } from './components/TelemetryPanel';
import { TwinViewport } from './components/TwinViewport';
import { canScan } from './utils/acquisition';
import { useTwinBackend } from './hooks/useTwinBackend';
import type { LayerVisibility, SurfaceType } from './types/twin';

type WorkbenchTab = 'inspector' | 'friction' | 'diagnostics';

const WORKBENCH_TABS: Array<{
  id: WorkbenchTab;
  label: string;
  icon: typeof Box;
}> = [
  { id: 'inspector', label: '3D Inspector', icon: Box },
  { id: 'friction', label: 'Friction Lab', icon: Gauge },
  { id: 'diagnostics', label: 'Diagnostics', icon: ClipboardCheck },
];

const SURFACES: Array<{ id: SurfaceType; label: string }> = [
  { id: 'acrylic', label: 'Acrylic' },
  { id: 'fabric', label: 'Fabric' },
  { id: 'silicone', label: 'Silicone' },
];

export default function App() {
  const {
    health,
    profiles,
    twin,
    telemetry,
    hardwareStatus,
    hardwareMessage,
    hardwareFallbackUsed,
    isSwitchingHardware,
    isCalibratingHardware,
    wsStatus,
    isLoading,
    isScanning,
    error,
    startScan,
    refreshLatest,
    refreshPorts,
    switchHardwareMode,
    calibrateEmptyTable,
    getExportUrl,
  } = useTwinBackend();

  const [activeTab, setActiveTab] = useState<WorkbenchTab>('inspector');
  const [selectedProfile, setSelectedProfile] = useState<string>('trick_cube');
  const [selectedSurface, setSelectedSurface] = useState<SurfaceType>('acrylic');
  const [layers, setLayers] = useState<LayerVisibility>({
    mesh: true,
    com: true,
    magnetic: true,
    grasp: true,
    coacd: false,
  });

  // Sync selectors when a twin result arrives from backend
  useEffect(() => {
    if (twin) {
      setSelectedProfile(twin.profile_id);
      setSelectedSurface(twin.surface);
    }
  }, [twin]);

  const activeMode = hardwareStatus?.mode;
  const isBusy = isScanning || isCalibratingHardware || isSwitchingHardware || isLoading;

  const handleToggleLayer = (key: keyof LayerVisibility) => {
    setLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleRunScan = () => {
    void startScan(selectedProfile, selectedSurface, 42);
  };

  const handleProfileChange = (profileId: string) => {
    setSelectedProfile(profileId);
    // Only auto-trigger scans on dropdown change in mock mode; never fire real steppers unexpectedly in serial mode.
    if (!isBusy && activeMode === 'mock') {
      void startScan(profileId, selectedSurface, 42);
    }
  };

  const handleSurfaceChange = (surface: SurfaceType) => {
    setSelectedSurface(surface);
  };

  const progressPct = telemetry
    ? Math.round(Math.min(1, Math.max(0, telemetry.progress)) * 100)
    : twin
      ? 100
      : 0;
  const phaseLabel = telemetry?.phase ?? (twin ? 'ready' : 'idle');

  return (
    <div className="flex min-h-screen w-full flex-col bg-surface-950 text-zinc-100 lg:h-screen lg:overflow-hidden">
      {/* Top Workbench Bar (40px) */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-surface-700 bg-surface-900 px-3 xl:h-10 xl:flex-nowrap lg:py-0 py-1.5">
        {/* Left: Brand + View Tabs */}
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 pr-1">
            <Crosshair className="h-3.5 w-3.5 shrink-0 stroke-[1.9] text-sky-400" />
            <span className="text-[13px] font-semibold tracking-tight text-zinc-100">
              BaryTwin
            </span>
          </div>

          <div className="hidden h-4 w-px bg-surface-700 sm:block" />

          {/* Primary View Mode Tabs */}
          <nav
            aria-label="Workbench Views"
            className="flex items-center gap-0.5 self-stretch"
            role="tablist"
          >
            {WORKBENCH_TABS.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  data-view-tab={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`relative flex items-center gap-1.5 px-1 sm:px-2.5 py-2 text-xs font-medium transition-colors lg:h-10 lg:py-0 ${
                    isActive
                      ? 'text-zinc-100'
                      : 'text-zinc-500 hover:bg-surface-850 hover:text-zinc-300'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5 shrink-0 stroke-[1.75]" />
                  <span className="whitespace-nowrap">{tab.label}</span>
                  {isActive && (
                    <span className="absolute inset-x-0 bottom-0 h-[2px] bg-sky-400" />
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Right: Quick Target Profile, Surface & Run Scan */}
        <div className="flex flex-wrap items-center gap-2">
          <select
            id="profile-select"
            aria-label="Target Profile"
            value={selectedProfile}
            onChange={(e) => handleProfileChange(e.target.value)}
            disabled={isBusy}
            className="h-7 max-w-[200px] rounded-sm border border-surface-700 bg-surface-950 px-2 font-mono text-[11px] text-zinc-200 outline-none transition-colors focus:border-zinc-500 disabled:opacity-50"
          >
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>

          <div
            className="hidden items-center border border-surface-700 bg-surface-950 sm:flex"
            role="group"
            aria-label="Friction Surface"
          >
            {SURFACES.map((s) => {
              const active = selectedSurface === s.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  disabled={isBusy}
                  onClick={() => handleSurfaceChange(s.id)}
                  className={`h-[26px] px-2 font-mono text-[10px] uppercase tracking-wide transition-colors ${
                    active
                      ? 'bg-surface-800 text-zinc-100'
                      : 'text-zinc-500 hover:text-zinc-300'
                  } disabled:opacity-50`}
                >
                  {s.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={handleRunScan}
            disabled={isBusy || !canScan(hardwareStatus)}
            title={activeMode === 'serial' && !canScan(hardwareStatus)
              ? 'Connect and zero the empty table before scanning' : undefined}
            className="inline-flex h-7 items-center gap-1.5 rounded-sm bg-zinc-100 px-3 font-mono text-[11px] font-semibold uppercase tracking-wide text-zinc-950 tabular-nums transition-colors hover:bg-white active:bg-zinc-200 disabled:cursor-not-allowed disabled:bg-surface-800 disabled:text-zinc-500"
          >
            <Play className={`h-3 w-3 fill-current ${isScanning ? 'animate-pulse' : ''}`} />
            <span>{isScanning ? `${progressPct}%` : isCalibratingHardware ? 'Calibrating' : 'Run Scan'}</span>
          </button>
        </div>
      </header>

      {twin && (
        <div role="status" className="shrink-0 border-b border-surface-700 bg-surface-900 px-3 py-1 font-mono text-[11px] text-sky-200">
          {twin.source === 'serial'
            ? 'Serial load cells, IMU and magnetic data · Synthetic geometry, friction, video and slide reference'
            : twin.source === 'loopback'
              ? 'Serial loopback · All inputs are synthetic'
              : 'Mock scan · All inputs are synthetic'}
          <span className="ml-2 text-zinc-300">{twin.profile_id} · {twin.surface}</span>
          {(selectedSurface !== twin.surface || selectedProfile !== twin.profile_id) && (
            <span className="ml-2 text-amber-300">Selection changed. Run a scan to update the result.</span>
          )}
        </div>
      )}

      {/* Optional Slim Error Strip */}
      {error && (
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-rose-500/40 bg-rose-500/10 px-3 py-1.5 font-mono text-[11px] text-rose-200">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => void refreshLatest()}
            className="inline-flex items-center gap-1 border border-rose-400/40 px-2 py-0.5 text-[10px] uppercase text-rose-100 transition hover:bg-rose-500/20"
          >
            <RefreshCw className="h-3 w-3" />
            Refresh status
          </button>
        </div>
      )}

      {/* Main Docked Split Workspace */}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* Left/Center Primary View Pane */}
        <main className="flex min-h-0 min-w-0 flex-1 flex-col bg-[#0d0f13]">
          {activeTab === 'inspector' && (
            <>
              <LayerSwitcher layers={layers} onToggle={handleToggleLayer} twin={twin} />
              <div className="flex min-h-[380px] flex-1 lg:min-h-0">
                <TwinViewport twin={twin} layers={layers} isLoading={isLoading} />
              </div>
            </>
          )}

          {activeTab === 'friction' && (
            <div className="min-h-0 flex-1 overflow-y-auto">
              {twin ? (
                <FrictionLab
                  key={twin.scan_id}
                  twin={twin}
                  selectedSurface={selectedSurface}
                  onSelectSurface={handleSurfaceChange}
                />
              ) : (
                <p className="p-6 font-mono text-xs text-zinc-400">Run a scan to load the incline simulation.</p>
              )}
            </div>
          )}

          {activeTab === 'diagnostics' && (
            <div className="min-h-0 flex-1 overflow-y-auto">
              <AiInspectorCard analysis={twin?.ai_analysis} twin={twin} />
            </div>
          )}
        </main>

        {/* Right Docked Property Inspector */}
        <aside
          aria-label="Property Inspector"
          className="flex min-h-0 w-full shrink-0 flex-col border-t border-surface-700 bg-surface-900 lg:w-[320px] lg:border-l lg:border-t-0 xl:w-[340px]"
        >
          <TelemetryPanel
            isLoading={isLoading}
            selectedProfile={selectedProfile}
            selectedSurface={selectedSurface}
            onSelectSurface={handleSurfaceChange}
            isScanning={isScanning}
            telemetry={telemetry}
            twin={twin}
            getExportUrl={getExportUrl}
            hardwareStatus={hardwareStatus}
            hardwareMessage={hardwareMessage}
            hardwareFallbackUsed={hardwareFallbackUsed}
            isSwitchingHardware={isSwitchingHardware}
            isCalibratingHardware={isCalibratingHardware}
            onRefreshPorts={() => void refreshPorts()}
            onSwitchHardwareMode={(mode, port) => void switchHardwareMode(mode, port)}
            onCalibrateEmptyTable={() => void calibrateEmptyTable()}
          />
        </aside>
      </div>

      {/* Bottom 26px Status Bar */}
      <footer
        aria-label="Workbench Status Bar"
        className="flex h-[26px] shrink-0 items-center justify-between gap-3 border-t border-surface-700 bg-surface-950 px-3 font-mono text-[10px] tabular-nums text-zinc-400"
      >
        <div className="flex min-w-0 items-center gap-3 overflow-hidden">
          <span className="inline-flex shrink-0 items-center gap-1.5 text-zinc-300">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                wsStatus === 'connected'
                  ? 'bg-emerald-400'
                  : wsStatus === 'connecting'
                    ? 'bg-amber-400'
                    : 'bg-zinc-600'
              }`}
            />
            {wsStatus === 'connected' ? 'WS LIVE' : wsStatus === 'connecting' ? 'WS SYNC' : 'REST'}
          </span>

          <span className="h-3 w-px shrink-0 bg-surface-700" />

          <span
            className={`shrink-0 uppercase ${
              activeMode === 'serial' && hardwareStatus?.connected ? 'text-sky-300' : 'text-zinc-400'
            }`}
          >
            {activeMode === 'serial'
              ? (hardwareStatus?.connected ? 'ESP32 SERIAL' : 'SERIAL OFFLINE')
              : activeMode === 'mock' ? 'MOCK SIM' : 'MODE UNKNOWN'}
          </span>

          <span className="hidden h-3 w-px shrink-0 bg-surface-700 sm:inline-block" />

          <span className="hidden truncate text-zinc-400 sm:inline">
            {twin ? `${twin.profile_id} · ${twin.surface}` : selectedProfile}
          </span>

          <span className="hidden h-3 w-px shrink-0 bg-surface-700 md:inline-block" />

          <span className="hidden shrink-0 uppercase text-zinc-500 md:inline">
            {isScanning ? `SCANNING ${progressPct}%` : phaseLabel}
          </span>
        </div>

        <div className="flex shrink-0 items-center gap-3">
          {twin && (
            <span className="hidden text-zinc-400 sm:inline">
              {twin.physics_com.cross_validation_error_mm == null
                ? 'CoM unverified'
                : `CoM Δ ${twin.physics_com.cross_validation_error_mm.toFixed(2)} mm`}
            </span>
          )}
          <span className="hidden h-3 w-px bg-surface-700 md:inline-block" />
          <span className="hidden text-zinc-500 md:inline">Z-UP → Y-UP</span>
          <span className="h-3 w-px bg-surface-700" />
          <span className="text-zinc-500">
            BaryTwin{health?.version ? ` v${health.version}` : ''}
          </span>
        </div>
      </footer>
    </div>
  );
}
