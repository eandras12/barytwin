import { Box, Crosshair, Hand, Layers, Magnet } from 'lucide-react';
import type { DigitalTwinResult, LayerVisibility } from '../types/twin';

interface LayerSwitcherProps {
  layers: LayerVisibility;
  onToggle: (key: keyof LayerVisibility) => void;
  twin: DigitalTwinResult | null;
}

interface LayerDef {
  key: keyof LayerVisibility;
  label: string;
  dotColor: string;
  icon: typeof Box;
  metric?: string;
}

export function LayerSwitcher({ layers, onToggle, twin }: LayerSwitcherProps) {
  const comErr = twin?.physics_com.cross_validation_error_mm != null ? `${twin.physics_com.cross_validation_error_mm.toFixed(2)}mm` : undefined;
  const dipoleInfo = twin ? `${twin.magnetic_xray.max_anomaly_uT.toFixed(0)}µT` : undefined;
  const graspInfo = twin?.grasp_synthesis.best_grasp
    ? `${(twin.grasp_synthesis.best_grasp.quality_score * 100).toFixed(0)}%`
    : undefined;
  const meshInfo = twin ? `${twin.geometry.faces.length}t` : undefined;
  const coacdInfo = twin?.coacd_collision ? `${twin.coacd_collision.hull_count}h` : undefined;

  const items: LayerDef[] = [
    { key: 'mesh', label: 'Mesh', dotColor: 'bg-sky-400', icon: Box, metric: meshInfo },
    { key: 'com', label: 'CoM', dotColor: 'bg-amber-400', icon: Crosshair, metric: comErr },
    { key: 'magnetic', label: 'Magnetic', dotColor: 'bg-rose-400', icon: Magnet, metric: dipoleInfo },
    { key: 'grasp', label: 'Grasp', dotColor: 'bg-emerald-400', icon: Hand, metric: graspInfo },
    { key: 'coacd', label: 'CoACD', dotColor: 'bg-violet-400', icon: Layers, metric: coacdInfo },
  ];

  return (
    <div
      className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-surface-700 bg-surface-900/95 px-2.5 py-1"
      role="group"
      aria-label="3D Inspection Layers"
    >
      <div className="flex flex-wrap items-center gap-0.5">
        <span className="mr-2 font-mono text-[10px] uppercase tracking-wider text-zinc-500">
          Layers
        </span>
        {items.map((item) => {
          const Icon = item.icon;
          const active = layers[item.key];
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => onToggle(item.key)}
              aria-pressed={active}
              data-layer={item.key}
              className={`flex items-center gap-1.5 rounded-sm px-2 py-1 text-[11px] font-medium transition-colors ${
                active
                  ? 'bg-surface-800 text-zinc-100'
                  : 'text-zinc-500 hover:bg-surface-850 hover:text-zinc-300'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  active ? item.dotColor : 'bg-zinc-700'
                }`}
              />
              <Icon className="h-3 w-3 shrink-0 stroke-[1.75]" />
              <span>{item.label}</span>
              {item.metric && (
                <span className="hidden font-mono text-[10px] tabular-nums text-zinc-500 sm:inline">
                  {item.metric}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <span className="hidden font-mono text-[10px] uppercase tracking-wider text-zinc-600 xl:inline">
        LMB Orbit · RMB Pan · Scroll Zoom
      </span>
    </div>
  );
}
