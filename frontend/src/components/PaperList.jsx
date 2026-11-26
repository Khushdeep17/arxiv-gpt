import React, { useState } from "react";
import PaperCard from "./PaperCard";
import { Sparkles, BookOpen, ChevronsUpDown } from "lucide-react";

export default function PaperList({
  papers,
  title = "Synthesized Papers",
  savedPaperUrls = [],
  onToggleSave,
  onDeepDive,
  onSwitchVersion,
  deepDivingUrl = null,
  deepDiveDisabled = false,
  defaultExpandFirst = true,
}) {
  const [expandAllState, setExpandAllState] = useState(undefined);

  if (!papers || !papers.length) {
    return (
      <div className="bg-dark-card rounded-2xl border border-dark-border p-8 sm:p-12 text-center shadow-lg">
        <div className="w-12 h-12 rounded-2xl bg-indigo-950/60 border border-indigo-800/40 flex items-center justify-center mx-auto mb-4 text-indigo-400">
          <BookOpen className="w-6 h-6" />
        </div>
        <h3 className="text-lg font-bold text-dark-primary mb-1">
          No research literature to display
        </h3>
        <p className="text-sm text-dark-secondary max-w-md mx-auto mb-6">
          Enter a topic, concept, or research question above to search recent publications on arXiv and generate structured summaries.
        </p>
        <div className="inline-flex items-center gap-2 text-xs font-medium text-dark-muted">
          <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
          <span>Structured paper retrieval &amp; extraction powered by arXiv + Groq</span>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Results Header & Expand/Collapse Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-2 border-b border-dark-border-subtle">
        <div className="flex items-center gap-2.5">
          <h2 className="text-xl font-bold text-dark-primary tracking-tight">
            {title}
          </h2>
          <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-indigo-950/60 text-indigo-300 border border-indigo-800/40">
            {papers.length} {papers.length === 1 ? "paper" : "papers"}
          </span>
        </div>

        <button
          type="button"
          onClick={() => setExpandAllState((prev) => (prev === true ? false : true))}
          className="min-h-[36px] inline-flex items-center gap-1.5 text-xs font-medium text-dark-secondary hover:text-dark-primary px-3 py-1.5 rounded-lg bg-dark-card hover:bg-dark-card-hover border border-dark-border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 cursor-pointer"
        >
          <ChevronsUpDown className="w-3.5 h-3.5 text-indigo-400" />
          <span>{expandAllState === true ? "Collapse All" : "Expand All"}</span>
        </button>
      </div>

      {/* Paper Cards List */}
      <div className="space-y-5">
        {papers.map((paper, i) => (
          <PaperCard
            key={paper.paper_id || paper.id || paper.url || i}
            paper={paper}
            index={i + 1}
            isSaved={Boolean(savedPaperUrls && savedPaperUrls.includes(paper.url))}
            onToggleSave={onToggleSave}
            onDeepDive={onDeepDive}
            onSwitchVersion={onSwitchVersion}
            isDeepDiving={Boolean(deepDivingUrl && paper.url && deepDivingUrl === paper.url.trim())}
            deepDiveDisabled={Boolean(deepDivingUrl) || deepDiveDisabled}
            defaultExpanded={defaultExpandFirst ? i === 0 : false}
            forceExpanded={expandAllState}
          />
        ))}
      </div>
    </div>
  );
}
