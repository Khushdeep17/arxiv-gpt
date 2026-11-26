import React from "react";
import { Sparkles, CheckCircle2, Loader2, ArrowRight, X } from "lucide-react";

const STAGES = [
  { key: "PLANNING", label: "Plan Query", desc: "Expanding search keywords" },
  { key: "FETCHING", label: "Fetch Papers", desc: "Querying arXiv catalog" },
  { key: "EVALUATING", label: "Check Relevance", desc: "Verifying topic alignment" },
  { key: "SUMMARIZING", label: "Summarize", desc: "Extracting key findings" },
  { key: "SYNTHESIZING", label: "Meta-Synthesis", desc: "Comparing across papers" },
  { key: "PERSISTING", label: "Finalize", desc: "Saving session & cache" },
];

export default function ResearchProgressStepper({
  stage,
  progress,
  message,
  includeSynthesis = false,
  onCancel,
}) {
  const stagesToDisplay = includeSynthesis
    ? STAGES
    : STAGES.filter((s) => s.key !== "SYNTHESIZING");

  const currentIdx = stagesToDisplay.findIndex((s) => s.key === stage);
  const activeIdx =
    currentIdx >= 0
      ? currentIdx
      : progress > 80
      ? stagesToDisplay.length - 1
      : progress > 30
      ? 2
      : 0;

  return (
    <div className="w-full max-w-4xl mx-auto my-6 p-6 bg-dark-card border border-indigo-500/30 rounded-2xl shadow-2xl backdrop-blur-md animate-fadeIn text-dark-primary">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-indigo-600 to-violet-500 flex items-center justify-center shadow-md shadow-indigo-500/20">
            <Sparkles className="w-5 h-5 text-white animate-spin-slow" />
          </div>
          <div>
            <h3 className="font-semibold text-dark-primary text-sm md:text-base">
              Research Pipeline
            </h3>
            <p className="text-xs text-dark-secondary">
              Searching arXiv &amp; synthesizing structured insights
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 px-3 py-1 bg-indigo-950/80 border border-indigo-500/30 rounded-full text-xs font-medium text-indigo-300">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400" />
            <span>{progress}%</span>
          </div>

          {onCancel && progress < 100 && (
            <button
              type="button"
              onClick={onCancel}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium text-dark-secondary hover:text-dark-primary bg-dark-inset hover:bg-dark-subtle border border-dark-border transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              title="Cancel running search"
            >
              <X className="w-3.5 h-3.5" />
              <span>Cancel</span>
            </button>
          )}
        </div>
      </div>

      {/* Progress Bar */}
      <div className="w-full bg-dark-inset rounded-full h-2 mb-6 overflow-hidden">
        <div
          className="bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 h-2 rounded-full transition-all duration-500 ease-out shadow-sm shadow-indigo-500/50"
          style={{ width: `${Math.max(5, Math.min(100, progress))}%` }}
        />
      </div>

      {/* Stage Chips */}
      <div
        className={`grid grid-cols-2 sm:grid-cols-3 ${
          includeSynthesis ? "md:grid-cols-6" : "md:grid-cols-5"
        } gap-2 mb-4`}
      >
        {stagesToDisplay.map((s, idx) => {
          const isDone = idx < activeIdx;
          const isCurrent = idx === activeIdx;

          return (
            <div
              key={s.key}
              className={`p-2.5 rounded-xl border text-left transition-all ${
                isCurrent
                  ? "bg-indigo-950/60 border-indigo-500/60 shadow-lg shadow-indigo-500/10 ring-1 ring-indigo-500/30"
                  : isDone
                  ? "bg-dark-subtle/60 border-emerald-500/30 text-dark-primary"
                  : "bg-dark-inset/60 border-dark-border-subtle text-dark-muted"
              }`}
            >
              <div className="flex items-center gap-1.5 mb-1">
                {isDone ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                ) : isCurrent ? (
                  <Loader2 className="w-3.5 h-3.5 text-indigo-400 animate-spin shrink-0" />
                ) : (
                  <span className="w-3.5 h-3.5 rounded-full border border-dark-border flex items-center justify-center text-[9px] text-dark-muted">
                    {idx + 1}
                  </span>
                )}
                <span
                  className={`text-xs font-medium truncate ${
                    isCurrent ? "text-indigo-200 font-semibold" : isDone ? "text-dark-primary" : "text-dark-muted"
                  }`}
                >
                  {s.label}
                </span>
              </div>
              <p className="text-[10px] text-dark-secondary truncate hidden sm:block">
                {s.desc}
              </p>
            </div>
          );
        })}
      </div>

      {/* Live Status Message */}
      {message && (
        <div className="flex items-center gap-2 text-xs text-dark-secondary bg-dark-inset px-3.5 py-2 rounded-lg border border-dark-border">
          <ArrowRight className="w-3.5 h-3.5 text-indigo-400 shrink-0 animate-pulse" />
          <span className="font-mono text-dark-secondary truncate">{message}</span>
        </div>
      )}
    </div>
  );
}
