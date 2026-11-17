import React, { useState, useEffect, useCallback, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  BookOpen,
  Menu,
  X,
  LogOut,
  AlertCircle,
  ChevronDown,
  Sparkles,
  ArrowRight,
  Compass,
  Search,
} from "lucide-react";

import SearchBar from "../components/SearchBar";
import PaperList from "../components/PaperList";
import HistorySidebar from "../components/HistorySidebar";
import { useAuth } from "../context/AuthContext";
import { searchPapers, fetchHistory, formatApiError } from "../services/api";

const STARTER_PROMPTS = [
  "DeepSeek-R1 and Reinforcement Learning Reasoning",
  "Direct Preference Optimization vs RLHF",
  "Sparse Mixture of Experts in Large Language Models",
  "Retrieval-Augmented Generation with Knowledge Graphs",
];

export default function WorkspacePage() {
  const { user, isAuthenticated, loading: authLoading, logout } = useAuth();
  const [searchParams] = useSearchParams();

  const [query, setQuery] = useState("");
  const [papers, setPapers] = useState([]);
  const [pdfFilename, setPdfFilename] = useState(null);
  const [synthesis, setSynthesis] = useState(null);
  const [optimizedQuery, setOptimizedQuery] = useState(null);
  const [executionTrace, setExecutionTrace] = useState(null);
  const [searchId, setSearchId] = useState(null);
  const [searchLoading, setSearchLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState([]);

  // Mobile drawer state
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  // User menu dropdown state
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const userMenuRef = useRef(null);

  // ---------------------------------------------------------------
  // Server-side history fetch for authenticated users
  // ---------------------------------------------------------------
  const loadServerHistory = useCallback(async () => {
    setHistoryLoading(true);
    try {
      const res = await fetchHistory();
      const entries = (res.data || []).map((entry) => ({
        id: entry.id,
        query: entry.query,
        timestamp: entry.timestamp,
        pdfFilename: entry.pdf_filename || null,
        synthesis: entry.synthesis || null,
        optimizedQuery: entry.optimized_query || null,
        papers: Array.isArray(entry.papers) ? entry.papers : [],
      }));
      setHistory(entries);
    } catch {
      // Keep existing local state on network error
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  // Sync history on auth state change
  const prevAuthRef = useRef(isAuthenticated);
  useEffect(() => {
    if (authLoading) return;

    if (isAuthenticated) {
      loadServerHistory();
    } else if (prevAuthRef.current === true) {
      setHistory([]);
    }
    prevAuthRef.current = isAuthenticated;
  }, [isAuthenticated, authLoading, loadServerHistory]);

  // ---------------------------------------------------------------
  // Search handler
  // ---------------------------------------------------------------
  const handleSearch = async ({ query: q, maxResults, generatePdf }) => {
    const cleanQ = (q || query).trim();
    if (!cleanQ) return;

    setSearchLoading(true);
    setError("");

    try {
      const res = await searchPapers({
        query: cleanQ,
        max_results: maxResults || 3,
        generate_pdf: generatePdf ?? true,
      });

      const paperList = (res.data?.papers || []).map((p, idx) => ({
        id: idx + 1,
        ...p,
      }));

      setPapers(paperList);
      setPdfFilename(res.data?.pdf_filename || null);
      setSynthesis(res.data?.synthesis || null);
      setOptimizedQuery(res.data?.optimized_query || null);
      setExecutionTrace(res.data?.execution_trace || null);
      setSearchId(res.data?.search_id || null);

      if (isAuthenticated) {
        loadServerHistory();
      } else {
        setHistory((prev) => [
          {
            id: res.data?.search_id || null,
            query: cleanQ,
            papers: paperList,
            pdfFilename: res.data?.pdf_filename || null,
            synthesis: res.data?.synthesis || null,
            optimizedQuery: res.data?.optimized_query || null,
            timestamp: new Date().toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            }),
          },
          ...prev,
        ]);
      }
    } catch (err) {
      setError(formatApiError(err, "Failed to complete research search."));
    } finally {
      setSearchLoading(false);
    }
  };

  // Support URL ?q=... query param on initial load
  const initialParamProcessed = useRef(false);
  useEffect(() => {
    const qParam = searchParams.get("q");
    if (qParam && !initialParamProcessed.current) {
      initialParamProcessed.current = true;
      setQuery(qParam);
      handleSearch({ query: qParam, maxResults: 3, generatePdf: true });
    }
  }, [searchParams]);

  // Close dropdown on outside click
  useEffect(() => {
    if (!userMenuOpen) return;
    const handleClick = (e) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target)) {
        setUserMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [userMenuOpen]);

  const handleLogout = () => {
    setUserMenuOpen(false);
    logout();
  };

  const displayName = user?.full_name || user?.email?.split("@")[0] || "Researcher";
  const userInitials = (user?.full_name || user?.email || "R")
    .substring(0, 2)
    .toUpperCase();

  return (
    <div className="h-screen h-[100dvh] w-full bg-dark-canvas text-dark-primary flex flex-col overflow-hidden selection:bg-indigo-600/30">
      {/* ── Top Navigation Bar (Fixed height, pinned at top) ────────── */}
      <header className="h-14 shrink-0 bg-dark-sidebar/95 backdrop-blur-md border-b border-dark-border-subtle px-4 sm:px-6 flex items-center justify-between z-30 shadow-xs">
        <div className="flex items-center gap-3">
          {/* Mobile History Drawer Toggle */}
          <button
            type="button"
            onClick={() => setMobileDrawerOpen(true)}
            className="md:hidden p-1.5 rounded-xl text-dark-secondary hover:text-dark-primary hover:bg-dark-card transition-colors"
            aria-label="Open history sidebar"
          >
            <Menu className="w-5 h-5" />
          </button>

          <Link to="/" className="flex items-center gap-2.5 group">
            <div className="w-8 h-8 rounded-xl bg-indigo-600 flex items-center justify-center text-white shadow-sm shadow-indigo-950 group-hover:bg-indigo-500 transition-colors">
              <BookOpen className="w-4 h-4" />
            </div>
            <div className="flex flex-col">
              <span className="text-base font-bold tracking-tight text-dark-primary leading-none">
                arXiv<span className="text-indigo-400">-GPT</span>
              </span>
              <span className="text-[10px] font-medium text-dark-muted tracking-wide mt-0.5">
                Research Studio
              </span>
            </div>
          </Link>
        </div>

        {/* Right Nav: Home link + Profile */}
        <div className="flex items-center gap-3">
          <Link
            to="/"
            className="text-xs font-medium text-dark-secondary hover:text-dark-primary px-2.5 py-1.5 rounded-lg hover:bg-dark-card transition-colors"
          >
            Home
          </Link>

          {isAuthenticated ? (
            <div className="relative" ref={userMenuRef}>
              <button
                type="button"
                onClick={() => setUserMenuOpen(!userMenuOpen)}
                className="flex items-center gap-2 pl-2 pr-2.5 py-1 rounded-xl border border-dark-border hover:border-slate-700
                           bg-dark-card hover:bg-dark-card-hover transition-colors text-xs font-semibold text-dark-secondary hover:text-dark-primary shadow-xs"
                aria-expanded={userMenuOpen}
                aria-haspopup="menu"
              >
                <span className="w-6 h-6 rounded-lg bg-indigo-600 text-white flex items-center justify-center text-[11px] font-bold">
                  {userInitials}
                </span>
                <span className="max-w-[120px] truncate hidden sm:inline text-dark-primary">
                  {displayName}
                </span>
                <ChevronDown className={`w-3.5 h-3.5 text-dark-muted transition-transform ${userMenuOpen ? "rotate-180" : ""}`} />
              </button>

              {userMenuOpen && (
                <div
                  role="menu"
                  className="absolute right-0 mt-2 w-56 rounded-2xl bg-dark-card border border-dark-border shadow-2xl py-1.5 z-40 text-xs animate-fadeIn"
                >
                  <div className="px-4 py-3 border-b border-dark-border-subtle">
                    <p className="font-semibold text-dark-primary truncate">
                      {user?.full_name || "Signed in"}
                    </p>
                    <p className="text-dark-muted truncate text-[11px] mt-0.5">
                      {user?.email}
                    </p>
                  </div>

                  <button
                    type="button"
                    role="menuitem"
                    onClick={handleLogout}
                    className="w-full flex items-center gap-2.5 px-4 py-2.5 text-dark-secondary hover:bg-dark-card-hover hover:text-rose-400 transition-colors font-medium text-left"
                  >
                    <LogOut className="w-4 h-4 text-dark-muted group-hover:text-rose-400" />
                    <span>Sign out</span>
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <Link
                to="/login"
                className="px-3 py-1.5 rounded-xl text-xs font-semibold text-dark-secondary hover:text-dark-primary hover:bg-dark-subtle transition-colors"
              >
                Sign in
              </Link>
              <Link
                to="/register"
                className="px-3 py-1.5 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-sm shadow-indigo-950 transition-colors"
              >
                Create account
              </Link>
            </div>
          )}
        </div>
      </header>

      {/* ── Main Workspace Layout (Sidebar pinned, Canvas independently scrolls) ── */}
      <div className="flex-1 flex overflow-hidden w-full">
        {/* Desktop History Sidebar (Pinned at 100% height, NEVER scrolls away) */}
        <div className="hidden md:flex flex-col w-72 lg:w-80 h-full border-r border-dark-border-subtle bg-dark-sidebar shrink-0 overflow-hidden">
          <HistorySidebar
            history={history}
            setPapers={setPapers}
            setPdfFilename={setPdfFilename}
            setQuery={setQuery}
            setSynthesis={setSynthesis}
            setOptimizedQuery={setOptimizedQuery}
            setSearchId={setSearchId}
            loading={historyLoading}
          />
        </div>

        {/* Mobile History Drawer Overlay */}
        {mobileDrawerOpen && (
          <div className="fixed inset-0 z-50 md:hidden flex">
            {/* Backdrop */}
            <div
              className="fixed inset-0 bg-black/70 backdrop-blur-xs transition-opacity"
              onClick={() => setMobileDrawerOpen(false)}
            />

            {/* Slide-in Panel */}
            <div className="relative w-72 max-w-[80vw] bg-dark-sidebar h-full shadow-2xl flex flex-col z-10 border-r border-dark-border">
              <div className="p-3 border-b border-dark-border-subtle flex items-center justify-between">
                <span className="text-xs font-bold text-dark-primary">Research History</span>
                <button
                  type="button"
                  onClick={() => setMobileDrawerOpen(false)}
                  className="p-1 rounded-lg text-dark-muted hover:text-dark-primary hover:bg-dark-subtle"
                  aria-label="Close drawer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="flex-1 overflow-hidden">
                <HistorySidebar
                  history={history}
                  setPapers={setPapers}
                  setPdfFilename={setPdfFilename}
                  setQuery={setQuery}
                  setSynthesis={setSynthesis}
                  setOptimizedQuery={setOptimizedQuery}
                  setSearchId={setSearchId}
                  loading={historyLoading}
                  onItemClick={() => setMobileDrawerOpen(false)}
                />
              </div>
            </div>
          </div>
        )}

        {/* Main Content Canvas (Only this element scrolls) */}
        <main className="flex-1 h-full overflow-y-auto px-4 sm:px-8 py-8 sm:py-10">
          <div className="max-w-4xl mx-auto space-y-8">
            {/* Search Input Section */}
            <SearchBar
              query={query}
              setQuery={setQuery}
              onSearch={handleSearch}
              loading={searchLoading}
            />

            {/* Error Notification */}
            {error && (
              <div
                role="alert"
                className="p-4 rounded-xl bg-rose-950/30 border border-rose-900/50 text-rose-300 text-sm flex items-start gap-3 shadow-xs"
              >
                <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                <div>
                  <h4 className="font-semibold text-rose-200">Search Encountered an Error</h4>
                  <p className="mt-0.5 text-xs text-rose-300/90">{error}</p>
                </div>
              </div>
            )}

            {/* Empty State Welcome — Shown when no search has been executed yet */}
            {papers.length === 0 && !searchLoading && (
              <div className="space-y-6 pt-4 text-center sm:text-left">
                <div className="space-y-1.5">
                  <h2 className="text-2xl font-bold text-dark-primary tracking-tight">
                    What would you like to research today?
                  </h2>
                  <p className="text-sm text-dark-secondary">
                    Search 2M+ scientific preprints across machine learning, physics, and computer science with automatic comparative synthesis.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
                  {STARTER_PROMPTS.map((prompt, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => {
                        setQuery(prompt);
                        handleSearch({ query: prompt, maxResults: 3, generatePdf: true });
                      }}
                      className="p-4 rounded-xl border border-dark-border bg-dark-card hover:bg-dark-card-hover hover:border-indigo-500/40 text-left transition-all cursor-pointer group shadow-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-xs font-semibold text-dark-primary group-hover:text-indigo-300 transition-colors">
                          {prompt}
                        </span>
                        <ArrowRight className="w-3.5 h-3.5 text-dark-muted group-hover:text-indigo-400 shrink-0 transition-colors mt-0.5" />
                      </div>
                      <p className="text-[11px] text-dark-muted mt-1.5">
                        Discover recent papers & generate meta-review
                      </p>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Paper Results Section */}
            {papers.length > 0 && (
              <PaperList
                papers={papers}
                pdfFilename={pdfFilename}
              />
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
