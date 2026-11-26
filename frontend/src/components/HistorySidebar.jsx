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
import { downloadPdfBlob } from "../services/api";

function parseUtcTimestamp(rawTimestamp) {
  if (!rawTimestamp) return null;
  const str = String(rawTimestamp).trim();
  const normalized =
    /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}/.test(str) && !/[Zz]|[+-]\d{2}:?\d{2}$/.test(str)
      ? `${str.replace(" ", "T")}Z`
      : str;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

function formatLocalTimestamp(rawTimestamp) {
  if (!rawTimestamp) return "Recent";
  const date = parseUtcTimestamp(rawTimestamp);
  if (!date) return String(rawTimestamp);

  const now = new Date();
  const isSameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();

  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const isYesterday =
    date.getFullYear() === yesterday.getFullYear() &&
    date.getMonth() === yesterday.getMonth() &&
    date.getDate() === yesterday.getDate();

  const timeStr = date.toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });

  if (isSameDay) return `Today, ${timeStr}`;
  if (isYesterday) return `Yesterday, ${timeStr}`;

  const dateStr = date.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
  return `${dateStr}, ${timeStr}`;
}

export default function HistorySidebar({
  history,
  isAuthenticated = false,
  activeSearchId = null,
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
  onDownloadError,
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
          className="w-full min-h-[40px] flex items-center gap-2 px-3.5 py-2.5 rounded-xl border border-dark-border bg-dark-card hover:bg-dark-card-hover hover:border-indigo-500/40 text-xs font-semibold text-dark-primary transition-all shadow-sm cursor-pointer group focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
        >
          <Plus className="w-4 h-4 text-indigo-400 group-hover:rotate-90 transition-transform" />
          <span>New Research</span>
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
                const isActive = Boolean(activeSearchId && entry.id === activeSearchId);

                return (
                  <div
                    key={entry.id || idx}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (!isEditing && (e.key === "Enter" || e.key === " ")) {
                        e.preventDefault();
                        handleHistoryClick(entry);
                      }
                    }}
                    className={`group relative rounded-xl border transition-all p-3 cursor-pointer shadow-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
                      isActive
                        ? "bg-indigo-950/40 border-indigo-500/70"
                        : entry.isPinned
                        ? "bg-dark-card border-indigo-500/40 hover:border-indigo-500/70"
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
                        className="flex-1 bg-dark-inset border border-indigo-500/60 rounded-lg px-2 py-1.5 text-xs text-dark-primary focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                        placeholder="Search title..."
                        aria-label="Rename research item"
                      />
                      <button
                        type="button"
                        onClick={(e) => handleSaveRename(e, entry)}
                        className="min-h-[32px] min-w-[32px] flex items-center justify-center p-1.5 rounded-md text-emerald-400 hover:bg-emerald-950/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                        title="Save rename"
                        aria-label="Save rename"
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={handleCancelRename}
                        className="min-h-[32px] min-w-[32px] flex items-center justify-center p-1.5 rounded-md text-dark-secondary hover:text-dark-primary hover:bg-dark-subtle focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                        title="Cancel"
                        aria-label="Cancel rename"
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
                        <span className="text-xs font-semibold text-dark-primary line-clamp-2 group-hover:text-indigo-300 transition-colors break-words">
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
                          className={`min-h-[32px] min-w-[32px] flex items-center justify-center p-1.5 rounded-lg transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 ${
                            isMenuOpen
                              ? "text-indigo-300 bg-dark-subtle"
                              : "text-dark-muted hover:text-dark-primary hover:bg-dark-subtle opacity-80 group-hover:opacity-100"
                          }`}
                          title="More options"
                          aria-label="More options"
                          aria-expanded={isMenuOpen}
                        >
                          <MoreVertical className="w-3.5 h-3.5" />
                        </button>

                        {/* Floating 3-Dots Dropdown Menu */}
                        {isMenuOpen && (
                          <div
                            ref={menuRef}
                            onClick={(e) => e.stopPropagation()}
                            className="absolute right-0 top-8 z-50 w-36 bg-dark-sidebar border border-dark-border rounded-xl shadow-2xl p-1 text-xs backdrop-blur-md animate-fadeIn text-dark-primary"
                          >
                            {/* Pin / Unpin */}
                            <button
                              type="button"
                              onClick={(e) => handleTogglePin(e, entry)}
                              className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-dark-subtle hover:text-dark-primary transition-colors text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                            >
                              <Pin className={`w-3.5 h-3.5 ${entry.isPinned ? "text-indigo-400 fill-indigo-400" : "text-dark-secondary"}`} />
                              <span>{entry.isPinned ? "Unpin" : "Pin to top"}</span>
                            </button>

                            {/* Rename */}
                            <button
                              type="button"
                              onClick={(e) => handleStartRename(e, entry)}
                              className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-dark-subtle hover:text-dark-primary transition-colors text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                            >
                              <Pencil className="w-3.5 h-3.5 text-dark-secondary" />
                              <span>Rename</span>
                            </button>

                            <div className="my-1 border-t border-dark-border-subtle" />

                            {/* Delete */}
                            <button
                              type="button"
                              onClick={(e) => handleDelete(e, entry)}
                              className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-rose-950/50 text-rose-400 hover:text-rose-300 transition-colors text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-rose-500"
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
                  <span title={parseUtcTimestamp(entry.timestamp)?.toLocaleString() || ""}>
                    {formatLocalTimestamp(entry.timestamp)}
                  </span>

                  <div className="flex items-center gap-1">
                    {entry.pdfFilename && (
                      <button
                        type="button"
                        onClick={async (e) => {
                          e.stopPropagation();
                          try {
                            await downloadPdfBlob(entry.pdfFilename, entry.title || entry.query);
                          } catch (err) {
                            console.error("PDF download failed:", err);
                            if (onDownloadError) {
                              onDownloadError("Could not download PDF report. Open this session and recompile if needed.");
                            }
                          }
                        }}
                        title="Download summary PDF"
                        className="min-h-[32px] min-w-[32px] flex items-center justify-center p-1.5 rounded-lg text-dark-muted hover:text-indigo-400 hover:bg-indigo-950/50 transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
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
