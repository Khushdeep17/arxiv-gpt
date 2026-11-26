import React, { useState, useEffect, useRef } from "react";
import {
  ExternalLink,
  ChevronDown,
  ChevronUp,
  Calendar,
  Users,
  Tag,
  Sparkles,
  Quote,
  Check,
  Copy,
  Bookmark,
  Lightbulb,
  Cpu,
  TrendingUp,
  FileText,
  BookOpen,
  Loader2,
} from "lucide-react";
import {
  buildBibtex,
  renderRichInline,
  renderWhyItMattersCard,
  renderInsightCard,
} from "../utils/paperFormatting";

export default function PaperCard({
  paper,
  index,
  isSaved = false,
  onToggleSave,
  onDeepDive,
  onSwitchVersion,
  isDeepDiving = false,
  deepDiveDisabled = false,
  defaultExpanded,
  forceExpanded,
}) {
  const [expanded, setExpanded] = useState(
    typeof defaultExpanded === "boolean" ? defaultExpanded : index === 1
  );
  const [showAbstract, setShowAbstract] = useState(false);
  const [copiedCitation, setCopiedCitation] = useState(false);
  const [copiedBibtex, setCopiedBibtex] = useState(false);
  const prevSourceRef = useRef(paper.analysis_source);

  useEffect(() => {
    if (typeof forceExpanded === "boolean") {
      setExpanded(forceExpanded);
    }
  }, [forceExpanded]);

  useEffect(() => {
    if (prevSourceRef.current !== "full_pdf" && paper.analysis_source === "full_pdf") {
      setExpanded(true);
    }
    prevSourceRef.current = paper.analysis_source;
  }, [paper.analysis_source]);

  const s = paper.summary || {};

  const authors = Array.isArray(paper.authors)
    ? paper.authors.join(", ")
    : paper.authors || "Unknown authors";

  const handleCopyCitation = async () => {
    if (!s.citation || !navigator?.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(s.citation);
      setCopiedCitation(true);
      setTimeout(() => setCopiedCitation(false), 2000);
    } catch (err) {
      console.error("Failed to copy citation:", err);
    }
  };

  const handleCopyBibtex = async () => {
    if (!navigator?.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(buildBibtex(paper));
      setCopiedBibtex(true);
      setTimeout(() => setCopiedBibtex(false), 2000);
    } catch (err) {
      console.error("Failed to copy BibTeX:", err);
    }
  };

  return (
    <article className="bg-dark-card rounded-2xl border border-dark-border shadow-md hover:border-slate-700/80 hover:bg-dark-card-hover transition-all p-5 sm:p-7">
      {/* Top Header Row */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 mb-3">
        <div className="flex items-start gap-3 flex-1 min-w-0">
          <span className="w-7 h-7 rounded-lg bg-indigo-950/70 text-indigo-300 font-bold text-xs flex items-center justify-center shrink-0 mt-0.5 border border-indigo-800/50">
            {index}
          </span>
          <h3 className="text-lg sm:text-xl font-bold text-dark-primary leading-snug break-words">
            {paper.title}
          </h3>
        </div>

        {/* Actions: Bookmark, Individual Deep Dive & Original arXiv PDF */}
        <div className="flex flex-wrap items-center gap-2 shrink-0 self-start">
          {onToggleSave && (
            <button
              type="button"
              onClick={() => onToggleSave(paper)}
              title={isSaved ? "Remove from saved papers" : "Save / Bookmark paper"}
              aria-label={isSaved ? "Remove from saved papers" : "Save paper"}
              aria-pressed={isSaved}
              className={`min-h-[36px] min-w-[36px] flex items-center justify-center p-2 rounded-lg border transition-all cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
                isSaved
                  ? "bg-amber-950/40 border-amber-500/40 text-amber-400 hover:bg-amber-900/50"
                  : "bg-dark-subtle border-dark-border text-dark-secondary hover:text-amber-400 hover:border-amber-500/30"
              }`}
            >
              <Bookmark className={`w-4 h-4 ${isSaved ? "fill-amber-400 text-amber-400" : ""}`} />
            </button>
          )}

          {onDeepDive && paper.url && !paper.full_summary && paper.analysis_source !== "full_pdf" && (
            <button
              type="button"
              onClick={() => onDeepDive(paper)}
              disabled={deepDiveDisabled || isDeepDiving}
              title="Read full arXiv PDF for an in-depth technical breakdown of methods, experiments, ablations & limitations"
              className="min-h-[36px] inline-flex items-center gap-1.5 text-xs font-semibold text-violet-200 hover:text-white
                         bg-violet-950/70 hover:bg-violet-800/70 disabled:opacity-50 disabled:cursor-not-allowed
                         px-3 py-1.5 rounded-lg border border-violet-500/40 shrink-0 transition-colors cursor-pointer
                         focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-400"
            >
              {isDeepDiving ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-violet-300" />
                  <span>Analyzing PDF…</span>
                </>
              ) : (
                <>
                  <BookOpen className="w-3.5 h-3.5 text-violet-300" />
                  <span>Deep Dive</span>
                </>
              )}
            </button>
          )}

          {paper.url && (
            <a
              href={paper.url}
              target="_blank"
              rel="noopener noreferrer"
              className="min-h-[36px] inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-300 hover:text-indigo-200
                         bg-indigo-950/60 hover:bg-indigo-900/60 px-3 py-1.5 rounded-lg border border-indigo-800/50
                         shrink-0 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
            >
              <span>arXiv PDF</span>
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          )}
        </div>
      </div>

      {/* Metadata Row */}
      <div className="flex flex-wrap items-center gap-y-2 gap-x-4 text-xs text-dark-muted mb-4 ml-0 sm:ml-10">
        <div className="flex items-center gap-1.5 min-w-0">
          <Users className="w-3.5 h-3.5 text-dark-muted shrink-0" />
          <span className="line-clamp-1 text-dark-secondary">{authors}</span>
        </div>

        {paper.published && (
          <div className="flex items-center gap-1.5 shrink-0">
            <Calendar className="w-3.5 h-3.5 text-dark-muted" />
            <span>{paper.published}</span>
          </div>
        )}

        {paper.category && (
          <div className="flex items-center gap-1.5 shrink-0">
            <Tag className="w-3.5 h-3.5 text-dark-muted" />
            <span className="px-2 py-0.5 rounded-md bg-dark-subtle text-dark-secondary font-medium border border-dark-border-subtle">
              {paper.category}
            </span>
          </div>
        )}

        {onSwitchVersion && paper.abstract_summary && paper.full_summary ? (
          <div
            role="group"
            aria-label="Summary depth version"
            className="inline-flex items-center gap-0.5 p-0.5 rounded-lg bg-dark-inset border border-dark-border"
          >
            <button
              type="button"
              aria-pressed={paper.analysis_source !== "full_pdf"}
              onClick={() => onSwitchVersion(paper, "abstract")}
              className={`px-2 py-0.5 rounded-md text-[11px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
                paper.analysis_source !== "full_pdf"
                  ? "bg-indigo-600 text-white shadow-sm"
                  : "text-dark-muted hover:text-dark-primary"
              }`}
            >
              Abstract Scan
            </button>
            <button
              type="button"
              aria-pressed={paper.analysis_source === "full_pdf"}
              onClick={() => onSwitchVersion(paper, "full_pdf")}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-400 ${
                paper.analysis_source === "full_pdf"
                  ? "bg-violet-600 text-white shadow-sm"
                  : "text-dark-muted hover:text-dark-primary"
              }`}
            >
              <FileText className="w-3 h-3" />
              <span>Full PDF Deep Dive</span>
            </button>
          </div>
        ) : paper.analysis_source === "full_pdf" ? (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md bg-violet-950/70 text-violet-200 font-semibold border border-violet-500/40">
            <FileText className="w-3 h-3 text-violet-300" />
            Full PDF Deep Dive
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-dark-subtle text-dark-muted font-medium border border-dark-border-subtle">
            Abstract Scan
          </span>
        )}
      </div>

      {/* TL;DR Highlight Callout */}
      <div className="bg-gradient-to-r from-indigo-950/45 via-dark-inset to-dark-inset border border-indigo-500/20 border-l-4 border-l-indigo-500 p-4 sm:p-5 rounded-xl my-4 ml-0 sm:ml-10 shadow-inner">
        <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-indigo-300 mb-1.5">
          <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
          <span>Executive Summary (TL;DR)</span>
        </div>
        <p className="text-sm sm:text-[15px] text-dark-primary leading-relaxed max-w-[75ch] break-words">
          {s.tldr ? renderRichInline(s.tldr, false) : "No structured summary available for this paper."}
        </p>
      </div>

      {/* Toggle Details Action */}
      <div className="ml-0 sm:ml-10 pt-1 flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setExpanded(!expanded)}
          aria-expanded={expanded}
          className="min-h-[36px] inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-400 hover:text-indigo-300
                     hover:underline px-2 py-1.5 -ml-2 rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 transition-colors cursor-pointer"
        >
          {expanded ? (
            <>
              <ChevronUp className="w-4 h-4" />
              <span>Hide Detailed Breakdown</span>
            </>
          ) : (
            <>
              <ChevronDown className="w-4 h-4" />
              <span>Show Contributions, Methods & Results</span>
            </>
          )}
        </button>

        <div className="flex flex-wrap items-center gap-1.5">
          {s.citation && (
            <button
              type="button"
              onClick={handleCopyCitation}
              className="min-h-[36px] text-xs text-dark-secondary hover:text-dark-primary inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg hover:bg-dark-subtle focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 transition-colors cursor-pointer"
              title="Copy academic citation"
            >
              {copiedCitation ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-emerald-400 font-medium">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5 text-dark-muted" />
                  <span>Copy Citation</span>
                </>
              )}
            </button>
          )}

          <button
            type="button"
            onClick={handleCopyBibtex}
            className="min-h-[36px] text-xs text-dark-secondary hover:text-dark-primary inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg hover:bg-dark-subtle focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 transition-colors cursor-pointer"
            title="Copy BibTeX entry for LaTeX / Zotero"
          >
            {copiedBibtex ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-emerald-400 font-medium">BibTeX Copied</span>
              </>
            ) : (
              <>
                <Quote className="w-3.5 h-3.5 text-dark-muted" />
                <span>Copy BibTeX</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Expanded Details Sections */}
      {expanded && (
        <div className="mt-4 pt-5 border-t border-dark-border-subtle space-y-4 ml-0 sm:ml-10 text-sm animate-fadeIn">
          {(s.key_contributions?.length > 0 || s.methods?.length > 0) && (
            <div
              className={
                paper.analysis_source === "full_pdf"
                  ? "space-y-4"
                  : "grid grid-cols-1 lg:grid-cols-2 gap-3.5"
              }
            >
              {renderInsightCard({
                title: "Key Contributions",
                items: s.key_contributions,
                icon: Lightbulb,
                containerClass: "bg-indigo-950/20 border-indigo-500/25",
                headerClass: "text-indigo-300",
                iconClass: "text-indigo-400",
                dotClass: "bg-indigo-400",
              })}
              {renderInsightCard({
                title: "Methods & Approach",
                items: s.methods,
                icon: Cpu,
                containerClass: "bg-sky-950/20 border-sky-500/25",
                headerClass: "text-sky-300",
                iconClass: "text-sky-400",
                dotClass: "bg-sky-400",
              })}
            </div>
          )}

          {renderInsightCard({
            title: "Primary Results",
            items: s.results,
            icon: TrendingUp,
            containerClass: "bg-emerald-950/20 border-emerald-500/30",
            headerClass: "text-emerald-300",
            iconClass: "text-emerald-400",
            dotClass: "bg-emerald-400",
            highlightMetrics: true,
          })}

          {s.why_it_matters && renderWhyItMattersCard(s.why_it_matters)}

          <div className="flex flex-wrap items-center justify-between gap-2.5 pt-1">
            {s.citation && (
              <div className="flex items-start gap-2.5 p-3 rounded-xl bg-dark-inset border border-dark-border text-xs text-dark-secondary font-mono max-w-[72ch] break-words">
                <Quote className="w-4 h-4 text-dark-muted shrink-0 mt-0.5" />
                <span className="italic select-all">{s.citation}</span>
              </div>
            )}

            {paper.abstract && (
              <button
                type="button"
                onClick={() => setShowAbstract((prev) => !prev)}
                aria-expanded={showAbstract}
                className="min-h-[34px] inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-dark-secondary hover:text-dark-primary bg-dark-inset hover:bg-dark-subtle border border-dark-border transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              >
                <FileText className="w-3.5 h-3.5 text-dark-muted" />
                <span>{showAbstract ? "Hide Original Abstract" : "View Original Abstract"}</span>
              </button>
            )}
          </div>

          {showAbstract && paper.abstract && (
            <div className="p-4 rounded-xl bg-dark-inset border border-dark-border-subtle text-xs sm:text-sm text-dark-secondary leading-relaxed space-y-1.5 animate-fadeIn">
              <span className="block text-[11px] font-bold uppercase tracking-wider text-dark-muted">
                Original arXiv Abstract
              </span>
              <p className="break-words">{paper.abstract}</p>
            </div>
          )}
        </div>
      )}
    </article>
  );
}
