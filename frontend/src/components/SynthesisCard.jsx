import React, { useState } from "react";
import {
  Sparkles,
  Layers,
  CheckCircle2,
  GitCompare,
  Compass,
  Copy,
  Check,
} from "lucide-react";

function buildSynthesisMarkdown(synthesis) {
  const sections = [];
  if (synthesis.executive_summary) {
    sections.push(`## Executive Meta-Review\n\n${synthesis.executive_summary}`);
  }
  if (synthesis.consensus?.length) {
    sections.push(
      `### Consensus & Patterns\n${synthesis.consensus.map((item) => `- ${item}`).join("\n")}`
    );
  }
  if (synthesis.contrasts?.length) {
    sections.push(
      `### Contrasts & Trade-offs\n${synthesis.contrasts.map((item) => `- ${item}`).join("\n")}`
    );
  }
  if (synthesis.open_gaps?.length) {
    sections.push(
      `### Open Research Gaps\n${synthesis.open_gaps.map((item) => `- ${item}`).join("\n")}`
    );
  }
  return sections.join("\n\n");
}

export default function SynthesisCard({ synthesis }) {
  const [copiedMarkdown, setCopiedMarkdown] = useState(false);

  if (!synthesis) return null;

  const {
    executive_summary: execSummary,
    consensus = [],
    contrasts = [],
    open_gaps: openGaps = [],
  } = synthesis;

  const handleCopyMarkdown = async () => {
    if (!navigator?.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(buildSynthesisMarkdown(synthesis));
      setCopiedMarkdown(true);
      setTimeout(() => setCopiedMarkdown(false), 2000);
    } catch (err) {
      console.error("Failed to copy synthesis markdown:", err);
    }
  };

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

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/10 text-indigo-300 border border-indigo-500/30">
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            Comparative Meta-Review
          </span>
          <button
            type="button"
            onClick={handleCopyMarkdown}
            className="min-h-[32px] inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-medium text-dark-secondary hover:text-dark-primary bg-dark-inset hover:bg-dark-subtle border border-dark-border transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
            title="Copy synthesis as Markdown"
          >
            {copiedMarkdown ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-emerald-400">Markdown Copied</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5 text-dark-muted" />
                <span>Copy Markdown</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Executive Summary */}
      {execSummary && (
        <div className="p-4 sm:p-5 rounded-xl bg-dark-subtle/40 border border-dark-border">
          <h4 className="text-xs font-bold uppercase tracking-wider text-indigo-400 mb-1.5">
            Executive Meta-Review
          </h4>
          <p className="text-sm sm:text-[15px] text-dark-primary leading-relaxed max-w-[75ch]">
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
          <ul className="space-y-2 text-sm text-dark-secondary leading-relaxed flex-1">
            {consensus.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0 mt-2" />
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
          <ul className="space-y-2 text-sm text-dark-secondary leading-relaxed flex-1">
            {contrasts.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0 mt-2" />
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
          <ul className="space-y-2 text-sm text-dark-secondary leading-relaxed flex-1">
            {openGaps.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-purple-500 shrink-0 mt-2" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
