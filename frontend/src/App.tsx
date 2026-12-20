import { useEffect, useState } from 'react';
import { AlertTriangle, Cpu, RefreshCw, Wifi, WifiOff } from 'lucide-react';
import { AiInspectorCard } from './components/AiInspectorCard';
import { FrictionLab } from './components/FrictionLab';
import { LayerSwitcher } from './components/LayerSwitcher';
import { TelemetryPanel } from './components/TelemetryPanel';
import { TwinViewport } from './components/TwinViewport';
import { useTwinBackend } from './hooks/useTwinBackend';
import type { LayerVisibility, SurfaceType } from './types/twin';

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
    wsStatus,
    isLoading,
    isScanning,
    error,
    startScan,
    refreshLatest,
    refreshPorts,
    switchHardwareMode,
    getExportUrl,
  } = useTwinBackend();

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

  const handleToggleLayer = (key: keyof LayerVisibility) => {
    setLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleRunScan = () => {
    void startScan(selectedProfile, selectedSurface, 42);
  };

  const handleProfileChange = (profileId: string) => {
    setSelectedProfile(profileId);
    void startScan(profileId, selectedSurface, 42);
  };

  const handleSurfaceChange = (surface: SurfaceType) => {
    setSelectedSurface(surface);
  };

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-surface-950 text-slate-100">
      {/* Top Engineering Header */}
      <header className="sticky top-0 z-30 border-b border-surface-700/80 bg-surface-950/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-400/40 bg-cyan-500/15 text-cyan-300 shadow-[0_0_16px_rgba(34,211,238,0.2)]">
              <Cpu className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-slate-100">
                TwinForge <span className="text-cyan-400">3D</span>
              </h1>
              <p className="font-mono text-[11px] text-slate-400">
                Real2Sim Physical Digital Twin Studio
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
            <span
              className={`rounded-md border px-2.5 py-1 uppercase ${
                (hardwareStatus?.mode ?? health?.mode) === 'serial'
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                  : 'border-surface-700 bg-surface-900 text-amber-300'
              }`}
            >
              MODE: {hardwareStatus?.mode ?? health?.mode ?? 'mock'}{' '}
              {health?.version ? `v${health.version}` : ''}
            </span>

            {wsStatus === 'connected' ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1 text-emerald-300">
                <Wifi className="h-3.5 w-3.5" />
                WS LIVE
              </span>
            ) : wsStatus === 'connecting' ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-amber-300">
                <Wifi className="h-3.5 w-3.5 animate-pulse" />
                WS CONNECTING
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-600/60 bg-surface-900 px-2.5 py-1 text-slate-400">
                <WifiOff className="h-3.5 w-3.5" />
                REST FALLBACK
              </span>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto flex max-w-[1600px] flex-col gap-4 p-4">
        {error && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={() => void refreshLatest()}
              className="inline-flex items-center gap-1.5 rounded-md border border-rose-400/40 bg-rose-500/20 px-2.5 py-1 font-mono text-[11px] font-semibold text-rose-100 transition hover:bg-rose-500/30"
            >
              <RefreshCw className="h-3 w-3" />
              Retry
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
          {/* Primary 3D Inspection + Rapier.js Friction Lab */}
          <div className="flex min-w-0 flex-col gap-4 xl:col-span-8">
            <LayerSwitcher layers={layers} onToggle={handleToggleLayer} twin={twin} />
            <TwinViewport twin={twin} layers={layers} isLoading={isLoading} />
            <FrictionLab
              twin={twin}
              selectedSurface={selectedSurface}
              onSelectSurface={handleSurfaceChange}
            />
            <AiInspectorCard analysis={twin?.ai_analysis} />
          </div>

          {/* Right Live Telemetry & Scanner Controls */}
          <div className="min-w-0 xl:col-span-4">
            <div className="xl:sticky xl:top-20">
              <TelemetryPanel
                profiles={profiles}
                selectedProfile={selectedProfile}
                selectedSurface={selectedSurface}
                onSelectProfile={handleProfileChange}
                onSelectSurface={handleSurfaceChange}
                onRunScan={handleRunScan}
                isScanning={isScanning}
                telemetry={telemetry}
                twin={twin}
                getExportUrl={getExportUrl}
                hardwareStatus={hardwareStatus}
                hardwareMessage={hardwareMessage}
                hardwareFallbackUsed={hardwareFallbackUsed}
                isSwitchingHardware={isSwitchingHardware}
                onRefreshPorts={() => void refreshPorts()}
                onSwitchHardwareMode={(mode, port) => void switchHardwareMode(mode, port)}
              />
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
