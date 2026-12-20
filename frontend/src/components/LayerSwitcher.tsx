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
  shortDesc: string;
  activeClasses: string;
  dotColor: string;
  icon: typeof Box;
  badge?: string;
}

export function LayerSwitcher({ layers, onToggle, twin }: LayerSwitcherProps) {
  const comErr = twin ? `${twin.physics_com.cross_validation_error_mm.toFixed(2)} mm` : undefined;
  const dipoleInfo = twin ? `${twin.magnetic_xray.max_anomaly_uT.toFixed(1)} µT` : undefined;
  const graspInfo = twin?.grasp_synthesis.best_grasp
    ? `Q ${(twin.grasp_synthesis.best_grasp.quality_score * 100).toFixed(0)}%`
    : undefined;
  const meshInfo = twin ? `${twin.geometry.faces.length} tris` : undefined;
  const coacdInfo = twin?.coacd_collision
    ? `${twin.coacd_collision.hull_count} ${twin.coacd_collision.hull_count === 1 ? 'hull' : 'hulls'}`
    : undefined;

  const items: LayerDef[] = [
    {
      key: 'mesh',
      label: 'Mesh',
      shortDesc: 'Watertight 3D',
      activeClasses: 'border-cyan-400/60 bg-cyan-500/15 text-cyan-200 shadow-[0_0_12px_rgba(34,211,238,0.18)]',
      dotColor: 'bg-cyan-400',
      icon: Box,
      badge: meshInfo,
    },
    {
      key: 'com',
      label: 'CoM',
      shortDesc: 'Center of Mass',
      activeClasses: 'border-amber-400/60 bg-amber-500/15 text-amber-200 shadow-[0_0_12px_rgba(245,158,11,0.18)]',
      dotColor: 'bg-amber-400',
      icon: Crosshair,
      badge: comErr,
    },
    {
      key: 'magnetic',
      label: 'Magnetic X-Ray',
      shortDesc: 'Hotspot & Dipole',
      activeClasses: 'border-rose-400/60 bg-rose-500/15 text-rose-200 shadow-[0_0_12px_rgba(244,63,94,0.18)]',
      dotColor: 'bg-rose-400',
      icon: Magnet,
      badge: dipoleInfo,
    },
    {
      key: 'grasp',
      label: 'Robot Grasp',
      shortDesc: 'Force-Closure',
      activeClasses: 'border-emerald-400/60 bg-emerald-500/15 text-emerald-200 shadow-[0_0_12px_rgba(16,185,129,0.18)]',
      dotColor: 'bg-emerald-400',
      icon: Hand,
      badge: graspInfo,
    },
    {
      key: 'coacd',
      label: 'CoACD Collision',
      shortDesc: 'Convex Hulls',
      activeClasses: 'border-violet-400/60 bg-violet-500/15 text-violet-200 shadow-[0_0_12px_rgba(167,139,250,0.2)]',
      dotColor: 'bg-violet-400',
      icon: Layers,
      badge: coacdInfo,
    },
  ];

  return (
    <div
      className="flex flex-wrap items-center gap-2 rounded-xl border border-surface-700/80 bg-surface-900/90 p-2 backdrop-blur-md"
      role="group"
      aria-label="3D Inspection Layers"
    >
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
            className={`group flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-all ${
              active
                ? item.activeClasses
                : 'border-surface-700/70 bg-surface-850/70 text-slate-400 hover:border-slate-500/70 hover:text-slate-200'
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full transition-opacity ${
                active ? `${item.dotColor} opacity-100` : 'bg-slate-600 opacity-50'
              }`}
            />
            <Icon className="h-3.5 w-3.5 shrink-0" />
            <span>{item.label}</span>
            {item.badge && (
              <span className="hidden rounded bg-black/30 px-1.5 py-0.5 font-mono text-[10px] opacity-85 sm:inline">
                {item.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
