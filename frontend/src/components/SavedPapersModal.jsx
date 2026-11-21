import React from "react";
import {
  Bookmark,
  X,
  ExternalLink,
  Trash2,
  Calendar,
  Users,
  Tag,
  BookOpen,
} from "lucide-react";

export default function SavedPapersModal({
  isOpen,
  onClose,
  savedPapers = [],
  onRemovePaper,
}) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end animate-fade-in">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/70 backdrop-blur-xs transition-opacity"
        onClick={onClose}
      />

      {/* Slide-over Panel */}
      <div className="relative w-full max-w-xl bg-slate-900 border-l border-slate-800 h-full shadow-2xl flex flex-col z-10 text-white">
        {/* Header */}
        <div className="p-5 border-b border-slate-800 flex items-center justify-between shrink-0 bg-slate-900/90 backdrop-blur-md">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
              <Bookmark className="w-4 h-4 fill-amber-400" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white leading-tight">
                Saved Papers
              </h2>
              <p className="text-[11px] text-slate-400">
                Personal reading list & bookmarked research
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-800 text-amber-400 border border-slate-700">
              {savedPapers.length} {savedPapers.length === 1 ? "paper" : "papers"}
            </span>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors cursor-pointer"
              aria-label="Close saved papers drawer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Saved Papers List */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {savedPapers.length === 0 ? (
            <div className="py-20 px-4 text-center">
              <div className="w-12 h-12 rounded-2xl bg-slate-800/80 border border-slate-700/60 flex items-center justify-center mx-auto mb-3 text-slate-500">
                <BookOpen className="w-6 h-6" />
              </div>
              <h3 className="text-sm font-bold text-slate-200 mb-1">
                No saved papers yet
              </h3>
              <p className="text-xs text-slate-400 max-w-sm mx-auto leading-relaxed">
                Whenever you search research topics, click the bookmark icon on any paper to save it to your reading list.
              </p>
            </div>
          ) : (
            savedPapers.map((paper, idx) => {
              const authors = Array.isArray(paper.authors)
                ? paper.authors.join(", ")
                : paper.authors || "Unknown authors";

              const summaryText = paper.summary?.tldr || paper.summary?.why_it_matters || "";

              return (
                <div
                  key={paper.paper_id || paper.saved_id || idx}
                  className="p-4 rounded-xl border border-slate-800 bg-slate-800/40 hover:bg-slate-800/70 hover:border-slate-700 transition-all space-y-3"
                >
                  <div className="flex items-start justify-between gap-3">
                    <h3 className="text-sm font-semibold text-slate-100 leading-snug line-clamp-2">
                      {paper.title}
                    </h3>
                    <button
                      type="button"
                      onClick={() => onRemovePaper(paper.paper_id || paper.url)}
                      title="Remove from saved papers"
                      className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-rose-950/40 transition-colors shrink-0 cursor-pointer"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>

                  {summaryText && (
                    <p className="text-xs text-slate-400 line-clamp-3 leading-relaxed">
                      {summaryText}
                    </p>
                  )}

                  {/* Metadata & Actions */}
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/60 text-[11px] text-slate-400">
                    <div className="flex items-center gap-3">
                      {paper.category && (
                        <span className="flex items-center gap-1 font-mono text-indigo-400 bg-indigo-950/40 px-2 py-0.5 rounded-md border border-indigo-800/30">
                          <Tag className="w-3 h-3" />
                          {paper.category}
                        </span>
                      )}
                      {paper.published && (
                        <span className="flex items-center gap-1">
                          <Calendar className="w-3 h-3 text-slate-500" />
                          {paper.published}
                        </span>
                      )}
                    </div>

                    {paper.url && (
                      <a
                        href={paper.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-400 hover:text-indigo-300"
                      >
                        <span>arXiv PDF</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
