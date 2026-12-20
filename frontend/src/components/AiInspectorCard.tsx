import { useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Hand,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import type { AiAnalysisResult } from '../types/twin';

interface AiInspectorCardProps {
  analysis?: AiAnalysisResult | null;
}

function getRiskBadgeStyle(level: string): { label: string; className: string } {
  const normalized = level.trim().toLowerCase();
  if (normalized === 'high') {
    return {
      label: 'HIGH RISK',
      className: 'border-rose-500/45 bg-rose-500/15 text-rose-200',
    };
  }
  if (normalized === 'medium') {
    return {
      label: 'MEDIUM RISK',
      className: 'border-amber-400/45 bg-amber-500/15 text-amber-200',
    };
  }
  return {
    label: 'LOW RISK',
    className: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300',
  };
}

export function AiInspectorCard({ analysis }: AiInspectorCardProps) {
  const [notesExpanded, setNotesExpanded] = useState<boolean>(true);

  if (!analysis) {
    return null;
  }

  const isGemini = analysis.provider === 'gemini_api';
  const riskBadge = getRiskBadgeStyle(analysis.friction_risk_level);
  const notes = Array.isArray(analysis.engineering_notes)
    ? analysis.engineering_notes
    : [];

  return (
    <section
      aria-label="AI Twin Inspector"
      className="flex min-w-0 flex-col gap-3 rounded-xl border border-surface-700/80 bg-surface-900/90 p-4"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles
            className={`h-4 w-4 shrink-0 ${
              isGemini ? 'text-indigo-400' : 'text-emerald-400'
            }`}
          />
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-100">
            AI Twin Inspector
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
          <span
            className={`rounded-full border px-2.5 py-0.5 font-semibold uppercase tracking-wide ${
              isGemini
                ? 'border-indigo-400/50 bg-indigo-500/15 text-cyan-200'
                : 'border-emerald-500/35 bg-slate-800/90 text-emerald-300'
            }`}
          >
            {isGemini ? 'GEMINI VISION' : 'OFFLINE HEURISTIC'}
          </span>
          {analysis.model && (
            <span className="max-w-full truncate rounded border border-surface-700 bg-surface-850 px-2 py-0.5 text-slate-400">
              {analysis.model}
            </span>
          )}
        </div>
      </div>

      {/* Category & Executive Summary */}
      <div className="space-y-1 rounded-lg border border-surface-700/70 bg-surface-950/70 p-3">
        <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
          Object Classification
        </div>
        <h3 className="break-words text-sm font-semibold text-slate-100">
          {analysis.object_category}
        </h3>
        <p className="break-words text-xs leading-relaxed text-slate-300">
          {analysis.summary}
        </p>
      </div>

      {/* Hidden Ferromagnetic Metal Status Banner */}
      {analysis.hidden_metal_alert ? (
        <div className="flex items-start gap-2.5 rounded-lg border border-rose-500/45 bg-rose-500/10 px-3 py-2.5 text-xs text-rose-200">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <div className="min-w-0 space-y-0.5">
            <div className="font-mono text-[11px] font-semibold uppercase tracking-wide text-rose-300">
              Hidden Ferromagnetic Anomaly Detected
            </div>
            <p className="break-words text-xs leading-snug text-rose-100/90">
              {analysis.hidden_metal_detail}
            </p>
          </div>
        </div>
      ) : (
        <div className="flex items-start gap-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
          <div className="min-w-0 space-y-0.5">
            <div className="font-mono text-[11px] font-semibold uppercase tracking-wide text-emerald-300">
              Magnetic X-Ray Clear
            </div>
            <p className="break-words text-xs leading-snug text-emerald-100/85">
              {analysis.hidden_metal_detail ||
                'No hidden ferromagnetic dipole anomalies detected.'}
            </p>
          </div>
        </div>
      )}

      {/* Grasp Recommendation + Friction Risk Badge */}
      <div className="flex flex-col gap-2 rounded-lg border border-surface-700/70 bg-surface-850/70 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            <Hand className="h-3.5 w-3.5 text-cyan-400" />
            <span>Robot Grasp Strategy</span>
          </div>
          <span
            className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${riskBadge.className}`}
          >
            Friction: {riskBadge.label}
          </span>
        </div>
        <p className="break-words text-xs leading-relaxed text-slate-200">
          {analysis.grasp_recommendation}
        </p>
      </div>

      {/* Collapsible Engineering Notes */}
      {notes.length > 0 && (
        <div className="rounded-lg border border-surface-700/70 bg-surface-950/60">
          <button
            type="button"
            onClick={() => setNotesExpanded((prev) => !prev)}
            aria-expanded={notesExpanded}
            className="flex w-full items-center justify-between px-3 py-2 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-300 transition hover:text-slate-100"
          >
            <span>Engineering Notes ({notes.length})</span>
            {notesExpanded ? (
              <ChevronUp className="h-3.5 w-3.5 text-slate-400" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            )}
          </button>
          {notesExpanded && (
            <ul className="space-y-1.5 border-t border-surface-700/60 px-3 py-2.5 text-xs text-slate-300">
              {notes.map((note, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400/80" />
                  <span className="min-w-0 break-words leading-snug">{note}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
