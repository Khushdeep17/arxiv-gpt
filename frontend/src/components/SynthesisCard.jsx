import React from "react";
import {
  Sparkles,
  Layers,
  CheckCircle2,
  GitCompare,
  Compass,
} from "lucide-react";

export default function SynthesisCard({ synthesis }) {
  if (!synthesis) return null;

  const {
    executive_summary: execSummary,
    consensus = [],
    contrasts = [],
    open_gaps: openGaps = [],
  } = synthesis;

  return (
    <section
      aria-label="Cross-Document Comparative Synthesis"
      className="rounded-2xl border border-dark-border bg-dark-card p-6 sm:p-7 shadow-lg space-y-6"
    >
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-dark-border-subtle">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-xl bg-indigo-600/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
            <Layers className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-base sm:text-lg font-bold text-dark-primary tracking-tight">
              Cross-Document Comparative Synthesis
            </h3>
            <p className="text-xs text-dark-secondary">
              Multi-paper consensus, methodological trade-offs, and research frontiers
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-300 border border-indigo-500/30">
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            Comparative Meta-Review
          </span>
        </div>
      </div>

      {/* Executive Summary */}
      {execSummary && (
        <div className="p-4 sm:p-5 rounded-xl bg-dark-subtle/40 border border-dark-border">
          <h4 className="text-xs font-bold uppercase tracking-wider text-indigo-400 mb-1.5">
            Executive Meta-Review
          </h4>
          <p className="text-sm text-dark-primary leading-relaxed">
            {execSummary}
          </p>
        </div>
      )}

      {/* Three Comparative Columns */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Consensus */}
        <div className="p-4 rounded-xl bg-dark-subtle/50 border border-dark-border flex flex-col space-y-2.5">
          <div className="flex items-center gap-2 text-emerald-400">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <h5 className="text-xs font-bold uppercase tracking-wider">
              Consensus & Patterns
            </h5>
          </div>
          <ul className="space-y-2 text-xs text-dark-secondary leading-relaxed flex-1">
            {consensus.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0 mt-1.5" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        {/* Contrasts & Trade-offs */}
        <div className="p-4 rounded-xl bg-dark-subtle/50 border border-dark-border flex flex-col space-y-2.5">
          <div className="flex items-center gap-2 text-amber-400">
            <GitCompare className="w-4 h-4 shrink-0" />
            <h5 className="text-xs font-bold uppercase tracking-wider">
              Contrasts & Trade-offs
            </h5>
          </div>
          <ul className="space-y-2 text-xs text-dark-secondary leading-relaxed flex-1">
            {contrasts.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0 mt-1.5" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        {/* Open Gaps */}
        <div className="p-4 rounded-xl bg-dark-subtle/50 border border-dark-border flex flex-col space-y-2.5">
          <div className="flex items-center gap-2 text-purple-400">
            <Compass className="w-4 h-4 shrink-0" />
            <h5 className="text-xs font-bold uppercase tracking-wider">
              Open Research Gaps
            </h5>
          </div>
          <ul className="space-y-2 text-xs text-dark-secondary leading-relaxed flex-1">
            {openGaps.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-purple-500 shrink-0 mt-1.5" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
