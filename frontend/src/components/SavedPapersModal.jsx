import React, { useState, useEffect, useMemo } from "react";
import { Bookmark, X, BookOpen, Search, Loader2 } from "lucide-react";

import PaperList from "./PaperList";

export default function SavedPapersModal({
  isOpen,
  onClose,
  savedPapers = [],
  loading = false,
  onRemovePaper,
  onSwitchVersion,
}) {
  const [filterQuery, setFilterQuery] = useState("");

  useEffect(() => {
    if (!isOpen) return undefined;
    const handleKeyDown = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  const visiblePapers = useMemo(() => {
    const q = filterQuery.trim().toLowerCase();
    if (!q) return savedPapers;
    return savedPapers.filter((paper) => {
      const authorsText = Array.isArray(paper.authors)
        ? paper.authors.join(" ")
        : paper.authors || "";
      return [paper.title, authorsText, paper.category, paper.summary?.tldr]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  }, [savedPapers, filterQuery]);

  const savedUrls = useMemo(
    () => savedPapers.map((p) => p.url).filter(Boolean),
    [savedPapers]
  );

  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="saved-papers-title"
      className="fixed inset-0 z-50 flex justify-end animate-fadeIn"
    >
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/70 backdrop-blur-sm transition-opacity"
        onClick={onClose}
      />

      {/* Right Slide-over Sidebar */}
      <div className="relative w-full max-w-4xl bg-dark-canvas border-l border-dark-border h-full shadow-2xl flex flex-col z-10 text-dark-primary">
        {/* Top Bar */}
        <div className="px-5 py-4 border-b border-dark-border-subtle flex items-center justify-between shrink-0 bg-dark-sidebar/95 backdrop-blur-md">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
              <Bookmark className="w-4 h-4 fill-amber-400" />
            </div>
            <div>
              <h2 id="saved-papers-title" className="text-base font-bold text-dark-primary leading-tight">
                Saved Papers
              </h2>
              <p className="text-[11px] text-dark-secondary">
                Personal reading list — expand any paper to view saved insights
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-dark-subtle text-amber-400 border border-dark-border">
              {savedPapers.length} {savedPapers.length === 1 ? "paper" : "papers"}
            </span>
            <button
              type="button"
              onClick={onClose}
              className="min-h-[36px] min-w-[36px] flex items-center justify-center p-1.5 rounded-lg text-dark-secondary hover:text-dark-primary hover:bg-dark-subtle transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              aria-label="Close saved papers drawer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Scrollable Saved Papers List */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-7 py-6 space-y-6">
          {loading ? (
            <div className="py-20 text-center">
              <Loader2 className="w-7 h-7 animate-spin text-indigo-400 mx-auto mb-3" />
              <p className="text-xs text-dark-secondary">Loading saved papers…</p>
            </div>
          ) : savedPapers.length === 0 ? (
            <div className="py-20 px-4 text-center">
              <div className="w-12 h-12 rounded-2xl bg-dark-card border border-dark-border flex items-center justify-center mx-auto mb-3 text-dark-muted">
                <BookOpen className="w-6 h-6" />
              </div>
              <h3 className="text-sm font-bold text-dark-primary mb-1">
                No saved papers yet
              </h3>
              <p className="text-xs text-dark-secondary max-w-sm mx-auto leading-relaxed">
                Bookmark any paper in your research workspace to save all extracted insights to your personal reading list.
              </p>
            </div>
          ) : (
            <>
              {savedPapers.length > 1 && (
                <div className="relative">
                  <Search className="w-4 h-4 text-dark-muted absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="search"
                    value={filterQuery}
                    onChange={(e) => setFilterQuery(e.target.value)}
                    placeholder="Filter saved papers by title, author, or category..."
                    aria-label="Filter saved papers"
                    className="w-full pl-10 pr-9 py-2.5 rounded-xl bg-dark-card border border-dark-border text-sm text-dark-primary placeholder:text-dark-muted focus:outline-none focus:ring-2 focus:ring-indigo-500 transition-colors"
                  />
                  {filterQuery && (
                    <button
                      type="button"
                      onClick={() => setFilterQuery("")}
                      aria-label="Clear saved filter"
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 rounded-lg text-dark-muted hover:text-dark-primary hover:bg-dark-subtle cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              )}

              {visiblePapers.length > 0 ? (
                <PaperList
                  papers={visiblePapers}
                  title="Saved Papers"
                  savedPaperUrls={savedUrls}
                  onToggleSave={onRemovePaper}
                  onSwitchVersion={onSwitchVersion}
                  defaultExpandFirst={false}
                />
              ) : (
                <div className="bg-dark-card rounded-2xl border border-dark-border p-8 text-center space-y-3">
                  <p className="text-sm text-dark-secondary">
                    No saved papers match "{filterQuery}".
                  </p>
                  <button
                    type="button"
                    onClick={() => setFilterQuery("")}
                    className="inline-flex items-center px-3.5 py-1.5 rounded-lg text-xs font-semibold text-indigo-300 bg-indigo-950/60 hover:bg-indigo-900/60 border border-indigo-800/50 cursor-pointer"
                  >
                    Clear Search
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
