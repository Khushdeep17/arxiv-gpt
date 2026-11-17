import React, { useState } from "react";
import {
  Sparkles,
  Layers,
  CheckCircle2,
  GitCompare,
  Compass,
  Activity,
  ChevronDown,
  ChevronUp,
  RotateCw,
} from "lucide-react";

export default function SynthesisCard({ synthesis, optimizedQuery, executionTrace }) {
  const [traceExpanded, setTraceExpanded] = useState(false);

  if (!synthesis) return null;

  const {
    executive_summary: execSummary,
    consensus = [],
    contrasts = [],
    open_gaps: openGaps = [],
  } = synthesis;

  const hasRetries = executionTrace?.some((s) => s.node === "refine_query");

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
          {hasRetries && (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-amber-500/10 text-amber-300 border border-amber-500/30">
              <RotateCw className="w-3 h-3 text-amber-400 animate-spin" />
              Self-Corrected
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-300 border border-indigo-500/30">
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            Comparative Meta-Review
          </span>
        </div>
      </div>

      {/* Query Optimization Pill & Execution Trace Toggle */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
        {optimizedQuery ? (
          <div className="text-dark-muted flex items-center gap-2 flex-wrap">
            <span className="font-semibold text-indigo-300">Targeted arXiv Query:</span>
            <code className="px-2 py-0.5 rounded bg-dark-canvas/80 text-dark-secondary font-mono text-[11px] border border-dark-border">
              {optimizedQuery}
            </code>
          </div>
        ) : <div />}

        {executionTrace && executionTrace.length > 0 && (
          <button
            type="button"
            onClick={() => setTraceExpanded((v) => !v)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-dark-subtle border border-dark-border hover:border-indigo-700/60 text-dark-secondary hover:text-dark-primary transition-colors text-xs self-start sm:self-auto cursor-pointer"
          >
            <Activity className="w-3.5 h-3.5 text-indigo-400" />
            <span>State Graph Trace ({executionTrace.length} steps)</span>
            {traceExpanded ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            )}
          </button>
        )}
      </div>

      {/* Expandable State Graph Trace Details */}
      {traceExpanded && executionTrace && (
        <div className="p-4 rounded-xl bg-dark-canvas/90 border border-dark-border space-y-2 text-xs font-mono">
          <div className="text-[11px] font-bold uppercase tracking-wider text-indigo-400 flex items-center gap-1.5 mb-2">
            <Activity className="w-3.5 h-3.5" />
            <span>Autonomous Execution Timeline</span>
          </div>
          <div className="space-y-1.5 divide-y divide-dark-border/40">
            {executionTrace.map((step, idx) => (
              <div key={idx} className="pt-1.5 first:pt-0 flex items-start justify-between gap-3">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-dark-card border border-dark-border text-dark-muted">
                    #{idx + 1}
                  </span>
                  <span className="font-bold text-indigo-300">{step.node}</span>
                  {step.iteration > 1 && (
                    <span className="text-[10px] px-1 rounded bg-amber-950 text-amber-300 border border-amber-800">
                      iter {step.iteration}
                    </span>
                  )}
                  <span className="text-dark-secondary text-[11px] font-sans">{step.details}</span>
                </div>
                <span className="text-[10px] text-dark-muted shrink-0">
                  {step.duration_ms}ms
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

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
