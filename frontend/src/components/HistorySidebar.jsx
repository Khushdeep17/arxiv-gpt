import React, { useState, useEffect, useRef } from "react";
import {
  Clock,
  FileDown,
  ArrowUpRight,
  Search,
  Plus,
  MoreVertical,
  Pin,
  Pencil,
  Trash2,
  Check,
  X,
} from "lucide-react";
import { downloadPdfUrl, downloadPdfBlob } from "../services/api";

export default function HistorySidebar({
  history,
  isAuthenticated = false,
  setPapers,
  setPdfFilename,
  setQuery,
  setSynthesis,
  setOptimizedQuery,
  setSearchId,
  loading = false,
  onItemClick,
  onNewResearch,
  onUpdateItem,
  onDeleteItem,
}) {
  const [activeMenuId, setActiveMenuId] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [editingTitle, setEditingTitle] = useState("");
  const menuRef = useRef(null);
  const editInputRef = useRef(null);

  // Close 3-dots dropdown when clicking outside
  useEffect(() => {
    function handleClickOutside(event) {
      if (menuRef.current && !menuRef.current.contains(event.target)) {
        setActiveMenuId(null);
      }
    }
    if (activeMenuId) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [activeMenuId]);

  // Focus input automatically when entering inline edit mode
  useEffect(() => {
    if (editingId && editInputRef.current) {
      editInputRef.current.focus();
      editInputRef.current.select();
    }
  }, [editingId]);

  const handleHistoryClick = (entry) => {
    if (!entry || editingId === entry.id) return;

    if (setQuery && entry.query) {
      setQuery(entry.query);
    }

    if (setSynthesis) {
      setSynthesis(entry.synthesis || null);
    }
    if (setOptimizedQuery) {
      setOptimizedQuery(entry.optimizedQuery || null);
    }
    if (setSearchId) {
      setSearchId(entry.id || null);
    }

    if (Array.isArray(entry.papers)) {
      setPapers(entry.papers);
      setPdfFilename(entry.pdfFilename || null);
    } else if (typeof entry.result === "string") {
      if (
        entry.result.includes("No papers found") ||
        entry.result.includes("Unable to process")
      ) {
        setPapers([]);
        setPdfFilename(null);
      } else {
        const paperList = entry.result
          .split("--------------------------------------------------")
          .filter((p) => p.trim())
          .map((p, idx) => ({
            id: idx + 1,
            title: p.trim().split("\n")[0] || "Untitled Paper",
            summary: { tldr: p.trim() },
          }));
        setPapers(paperList);
        setPdfFilename(entry.pdfFilename || null);
      }
    } else {
      setPapers([]);
      setPdfFilename(null);
    }

    if (onItemClick) {
      onItemClick();
    }
  };

  const handleNewResearchClick = () => {
    if (setQuery) setQuery("");
    if (setPapers) setPapers([]);
    if (setPdfFilename) setPdfFilename(null);
    if (setSynthesis) setSynthesis(null);
    if (setOptimizedQuery) setOptimizedQuery(null);
    if (setSearchId) setSearchId(null);
    if (onNewResearch) onNewResearch();
    if (onItemClick) onItemClick();
  };

  const handleStartRename = (e, entry) => {
    e.stopPropagation();
    setActiveMenuId(null);
    setEditingId(entry.id);
    setEditingTitle(entry.title || entry.query);
  };

  const handleSaveRename = (e, entry) => {
    e.stopPropagation();
    const cleanTitle = editingTitle.trim();
    if (onUpdateItem && entry.id) {
      onUpdateItem(entry.id, { title: cleanTitle || entry.query });
    }
    setEditingId(null);
  };

  const handleCancelRename = (e) => {
    e.stopPropagation();
    setEditingId(null);
  };

  const handleTogglePin = (e, entry) => {
    e.stopPropagation();
    setActiveMenuId(null);
    if (onUpdateItem && entry.id) {
      onUpdateItem(entry.id, { isPinned: !entry.isPinned });
    }
  };

  const handleDelete = (e, entry) => {
    e.stopPropagation();
    setActiveMenuId(null);
    if (onDeleteItem && entry.id) {
      onDeleteItem(entry.id);
    }
  };

  return (
    <aside className="flex flex-col h-full bg-dark-sidebar border-r border-dark-border-subtle">
      {/* Sidebar Header */}
      <div className="p-4 border-b border-dark-border-subtle flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2">
          <Clock className="w-4 h-4 text-indigo-400" />
          <h3 className="text-sm font-bold text-dark-primary tracking-tight">
            Research History
          </h3>
        </div>
        {isAuthenticated && history && history.length > 0 && (
          <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-dark-subtle text-dark-secondary border border-dark-border-subtle">
            {history.length}
          </span>
        )}
      </div>

      {/* ChatGPT-style "+ New Research" Action Button */}
      <div className="p-3 border-b border-dark-border-subtle shrink-0">
        <button
          type="button"
          onClick={handleNewResearchClick}
          className="w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl border border-dark-border bg-dark-card hover:bg-dark-card-hover hover:border-indigo-500/40 text-xs font-semibold text-dark-primary transition-all shadow-xs cursor-pointer group"
        >
          <div className="flex items-center gap-2">
            <Plus className="w-4 h-4 text-indigo-400 group-hover:rotate-90 transition-transform" />
            <span>New Research</span>
          </div>
          <span className="text-[10px] text-dark-muted px-1.5 py-0.5 rounded bg-dark-subtle border border-dark-border">
            Clear
          </span>
        </button>
      </div>

      {/* History Items List (Scrollable while header & new button stay pinned) */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2">
        {!isAuthenticated ? (
          <div className="py-16 px-4 text-center">
            <div className="w-9 h-9 rounded-xl bg-dark-subtle flex items-center justify-center mx-auto mb-3 text-dark-muted">
              <Clock className="w-4 h-4" />
            </div>
            <p className="text-xs font-semibold text-dark-secondary mb-1">
              Temporary Guest Session
            </p>
            <p className="text-[11px] text-dark-muted leading-relaxed">
              Searches are anonymous & ephemeral. Sign in to save and manage research history.
            </p>
          </div>
        ) : (
          <>
            {loading && (
              <div className="space-y-2.5 p-2">
                {[1, 2, 3].map((n) => (
                  <div
                    key={n}
                    className="h-16 rounded-xl bg-dark-subtle/50 animate-pulse border border-dark-border-subtle"
                  />
                ))}
              </div>
            )}

            {!loading && (!history || history.length === 0) && (
              <div className="py-12 px-4 text-center">
                <div className="w-9 h-9 rounded-xl bg-dark-subtle flex items-center justify-center mx-auto mb-3 text-dark-muted">
                  <Search className="w-4 h-4" />
                </div>
                <p className="text-xs font-semibold text-dark-secondary mb-1">
                  No recent searches
                </p>
                <p className="text-[11px] text-dark-muted leading-relaxed">
                  Your research queries will appear here automatically.
                </p>
              </div>
            )}

            {!loading &&
              history &&
              history.map((entry, idx) => {
                const isEditing = editingId === entry.id;
                const isMenuOpen = activeMenuId === entry.id;

                return (
                  <div
                    key={entry.id || idx}
                    className={`group relative rounded-xl border transition-all p-3 cursor-pointer shadow-xs ${
                      entry.isPinned
                        ? "bg-slate-900/80 border-indigo-500/40 hover:border-indigo-500/70"
                        : "border-dark-border-subtle bg-dark-card hover:bg-dark-card-hover hover:border-dark-border"
                    }`}
                    onClick={() => handleHistoryClick(entry)}
                  >
                {/* Top Row: Title / Edit Input & 3-Dots Action */}
                <div className="flex items-start justify-between gap-2 mb-1.5 relative">
                  {isEditing ? (
                    <div
                      className="flex items-center gap-1.5 w-full"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <input
                        ref={editInputRef}
                        type="text"
                        value={editingTitle}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") handleSaveRename(e, entry);
                          if (e.key === "Escape") handleCancelRename(e);
                        }}
                        className="flex-1 bg-slate-950 border border-indigo-500/60 rounded-lg px-2 py-1 text-xs text-white focus:outline-hidden focus:ring-1 focus:ring-indigo-500"
                        placeholder="Search title..."
                      />
                      <button
                        type="button"
                        onClick={(e) => handleSaveRename(e, entry)}
                        className="p-1 rounded-md text-emerald-400 hover:bg-emerald-950/40"
                        title="Save rename"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={handleCancelRename}
                        className="p-1 rounded-md text-slate-400 hover:text-slate-200 hover:bg-slate-800"
                        title="Cancel"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <div className="flex items-start gap-1.5 min-w-0 flex-1">
                        {entry.isPinned && (
                          <Pin className="w-3.5 h-3.5 text-indigo-400 fill-indigo-400 shrink-0 mt-0.5" />
                        )}
                        <span className="text-xs font-semibold text-dark-primary line-clamp-2 group-hover:text-indigo-400 transition-colors">
                          {entry.title || entry.query}
                        </span>
                      </div>

                      {/* 3-Dots Action Button */}
                      <div className="relative shrink-0 flex items-center">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setActiveMenuId(isMenuOpen ? null : entry.id);
                          }}
                          className={`p-1 rounded-md transition-all ${
                            isMenuOpen
                              ? "text-indigo-300 bg-slate-800"
                              : "text-dark-muted hover:text-dark-primary hover:bg-dark-subtle opacity-70 group-hover:opacity-100"
                          }`}
                          title="More options"
                          aria-label="More options"
                        >
                          <MoreVertical className="w-3.5 h-3.5" />
                        </button>

                        {/* Floating 3-Dots Dropdown Menu */}
                        {isMenuOpen && (
                          <div
                            ref={menuRef}
                            onClick={(e) => e.stopPropagation()}
                            className="absolute right-0 top-6 z-50 w-36 bg-slate-900 border border-slate-700/80 rounded-xl shadow-2xl p-1 text-xs backdrop-blur-md animate-fade-in text-slate-200"
                          >
                            {/* Pin / Unpin */}
                            <button
                              type="button"
                              onClick={(e) => handleTogglePin(e, entry)}
                              className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg hover:bg-slate-800/80 hover:text-white transition-colors text-left"
                            >
                              <Pin className={`w-3.5 h-3.5 ${entry.isPinned ? "text-indigo-400 fill-indigo-400" : "text-slate-400"}`} />
                              <span>{entry.isPinned ? "Unpin" : "Pin to top"}</span>
                            </button>

                            {/* Rename */}
                            <button
                              type="button"
                              onClick={(e) => handleStartRename(e, entry)}
                              className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg hover:bg-slate-800/80 hover:text-white transition-colors text-left"
                            >
                              <Pencil className="w-3.5 h-3.5 text-slate-400" />
                              <span>Rename</span>
                            </button>

                            <div className="my-1 border-t border-slate-800" />

                            {/* Delete */}
                            <button
                              type="button"
                              onClick={(e) => handleDelete(e, entry)}
                              className="w-full flex items-center gap-2 px-2.5 py-1.5 rounded-lg hover:bg-rose-950/50 text-rose-400 hover:text-rose-300 transition-colors text-left"
                            >
                              <Trash2 className="w-3.5 h-3.5 text-rose-400" />
                              <span>Delete</span>
                            </button>
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>

                {/* Bottom Row: Timestamp & PDF Download */}
                <div className="flex items-center justify-between text-[11px] text-dark-muted pt-1">
                  <span>{entry.timestamp || "Recent"}</span>

                  <div className="flex items-center gap-1.5">
                    {entry.pdfFilename && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          try {
                            downloadPdfBlob(entry.pdfFilename, entry.title || entry.query);
                          } catch (err) {
                            console.error("PDF download failed:", err);
                            window.open(downloadPdfUrl(entry.pdfFilename), "_blank");
                          }
                        }}
                        title="Download generated PDF report"
                        className="p-1 rounded text-dark-muted hover:text-indigo-400 hover:bg-indigo-950/50 transition-colors cursor-pointer"
                        aria-label={`Download PDF report for ${entry.query}`}
                      >
                        <FileDown className="w-3.5 h-3.5" />
                      </button>
                    )}
                    <ArrowUpRight className="w-3.5 h-3.5 text-dark-muted group-hover:text-indigo-400 shrink-0 transition-colors" />
                  </div>
                </div>
              </div>
            );
          })}
          </>
        )}
      </div>
    </aside>
  );
}
