import { useState } from 'react';
import {
  Info,
  ChevronDown,
  ChevronUp,
  ClipboardCheck,
  Hand,
  ShieldAlert,
} from 'lucide-react';
import type { AiAnalysisResult, DigitalTwinResult } from '../types/twin';

interface AiInspectorCardProps {
  analysis?: AiAnalysisResult | null;
  twin?: DigitalTwinResult | null;
}

function getRiskIndicator(level: string): { label: string; dotClass: string; textClass: string } {
  const normalized = level.trim().toLowerCase();
  if (normalized === 'high') {
    return { label: 'HIGH RISK', dotClass: 'bg-rose-400', textClass: 'text-rose-300' };
  }
  if (normalized === 'medium') {
    return { label: 'MEDIUM RISK', dotClass: 'bg-amber-400', textClass: 'text-amber-300' };
  }
  if (normalized === 'low') {
    return { label: 'LOW RISK', dotClass: 'bg-emerald-400', textClass: 'text-emerald-300' };
  }
  return { label: 'UNKNOWN', dotClass: 'bg-zinc-400', textClass: 'text-zinc-300' };
}

export function AiInspectorCard({ analysis, twin }: AiInspectorCardProps) {
  const [notesExpanded, setNotesExpanded] = useState<boolean>(true);

  if (!analysis) {
    return (
      <section
        aria-label="Engineering Diagnostics"
        className="flex h-full min-h-[240px] items-center justify-center bg-[#0d0f13] p-6 font-mono text-xs text-zinc-500"
      >
        Run a scan to populate engineering diagnostics.
      </section>
    );
  }

  const isVisionApi = analysis.provider === 'gemini_api';
  const risk = getRiskIndicator(analysis.friction_risk_level);
  const notes = Array.isArray(analysis.engineering_notes)
    ? analysis.engineering_notes
    : [];

  return (
    <section
      aria-label="Engineering Diagnostics"
      className="flex min-h-full min-w-0 flex-col divide-y divide-surface-700 bg-[#0d0f13]"
    >
      {/* Top Toolbar */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 bg-surface-900/95 px-4 py-1.5">
        <div className="flex items-center gap-2">
          <ClipboardCheck className="h-3.5 w-3.5 shrink-0 stroke-[1.75] text-zinc-400" />
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.08em] text-zinc-200">
            Engineering Diagnostics
          </h2>
        </div>

        <div className="flex items-center gap-3 font-mono text-[10px] text-zinc-400">
          <span className="uppercase text-zinc-300">
            {isVisionApi ? 'GEMINI API' : 'PHYSICS RULES'}
          </span>
          {analysis.model && (
            <>
              <span className="h-3 w-px bg-surface-700" />
              <span className="text-zinc-500">{analysis.model}</span>
            </>
          )}
        </div>
      </div>

      {/* Classification & Summary */}
      <div className="space-y-1.5 px-4 py-3.5">
        <div className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">
          Profile classification
        </div>
        <h3 className="break-words text-sm font-semibold text-zinc-100">
          {analysis.object_category}
        </h3>
        <p className="max-w-3xl break-words text-xs leading-relaxed text-zinc-400">
          {analysis.summary}
        </p>
      </div>

      {/* Hidden Ferromagnetic Anomaly Strip */}
      <div
        className={`flex items-start gap-2.5 border-l-2 px-4 py-3 text-xs ${
          analysis.hidden_metal_alert
            ? 'border-rose-400 bg-rose-500/[0.04]'
            : 'border-zinc-500 bg-zinc-500/[0.03]'
        }`}
      >
        {analysis.hidden_metal_alert ? (
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
        ) : (
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-zinc-400" />
        )}
        <div className="min-w-0 space-y-0.5">
          <div
            className={`font-mono text-[11px] font-semibold uppercase tracking-wide ${
              analysis.hidden_metal_alert ? 'text-rose-300' : 'text-zinc-300'
            }`}
          >
            {analysis.hidden_metal_alert
              ? 'Magnetic anomaly alert'
              : 'No magnetic alert'}
          </div>
          <p className="max-w-3xl break-words text-xs leading-relaxed text-zinc-300">
            {analysis.hidden_metal_detail ||
              'No independent evidence of material composition.'}
          </p>
        </div>
      </div>

      {/* Robot Grasp Strategy */}
      <div className="space-y-1.5 px-4 py-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
            <Hand className="h-3.5 w-3.5 text-zinc-400" />
            <span>Robot Grasp Strategy</span>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 font-mono text-[10px] font-medium uppercase ${risk.textClass}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${risk.dotClass}`} />
            Friction: {risk.label}
          </span>
        </div>
        <p className="max-w-3xl break-words text-xs leading-relaxed text-zinc-300">
          {analysis.grasp_recommendation}
        </p>
      </div>

      {/* Grasp Candidate Table (when twin available) */}
      {twin && twin.grasp_synthesis.candidates.length > 0 && (
        <div>
          <div className="bg-surface-900/70 px-4 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
            Soft-finger grasp candidates ({twin.grasp_synthesis.candidates.length})
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse font-mono text-[11px] tabular-nums">
              <thead>
                <tr className="border-b border-surface-800 text-left text-[10px] uppercase text-zinc-500">
                  <th className="px-4 py-1.5 font-medium">Rank</th>
                  <th className="px-3 py-1.5 font-medium">Width</th>
                  <th className="px-3 py-1.5 font-medium">CoM Moment Arm</th>
                  <th className="px-3 py-1.5 font-medium">Quality</th>
                  <th className="px-4 py-1.5 text-right font-medium">Cone test</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-800/70 text-zinc-300">
                {twin.grasp_synthesis.candidates.slice(0, 5).map((c) => (
                  <tr key={c.rank} className="hover:bg-surface-900/50">
                    <td className="px-4 py-1.5 text-zinc-400">#{c.rank}</td>
                    <td className="px-3 py-1.5">{(c.width_m * 1000).toFixed(1)} mm</td>
                    <td className="px-3 py-1.5">{(c.com_moment_arm_m * 1000).toFixed(2)} mm</td>
                    <td className="px-3 py-1.5">{(c.quality_score * 100).toFixed(0)}%</td>
                    <td
                      className={`px-4 py-1.5 text-right ${
                        c.force_closure ? 'text-emerald-400' : 'text-zinc-500'
                      }`}
                    >
                      {c.force_closure ? 'PASS' : 'NO'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Collapsible Engineering Notes */}
      {notes.length > 0 && (
        <div>
          <button
            type="button"
            onClick={() => setNotesExpanded((prev) => !prev)}
            aria-expanded={notesExpanded}
            className="flex w-full items-center justify-between bg-surface-900/70 px-4 py-2 text-left font-mono text-[10px] font-semibold uppercase tracking-wider text-zinc-400 transition hover:text-zinc-200"
          >
            <span>Engineering Notes ({notes.length})</span>
            {notesExpanded ? (
              <ChevronUp className="h-3.5 w-3.5 text-zinc-500" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5 text-zinc-500" />
            )}
          </button>
          {notesExpanded && (
            <ul className="divide-y divide-surface-800/60 px-4 py-1 text-xs text-zinc-300">
              {notes.map((note, idx) => (
                <li key={idx} className="flex items-start gap-2.5 py-2">
                  <span className="font-mono text-[10px] text-zinc-600">
                    {String(idx + 1).padStart(2, '0')}
                  </span>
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
