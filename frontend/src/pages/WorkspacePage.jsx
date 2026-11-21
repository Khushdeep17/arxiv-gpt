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
  Settings,
  Bookmark,
  Loader2,
  Clock,
  FileText,
  FileDown,
  CheckCircle2,
} from "lucide-react";

import SearchBar from "../components/SearchBar";
import PaperList from "../components/PaperList";
import SynthesisCard from "../components/SynthesisCard";
import HistorySidebar from "../components/HistorySidebar";
import ResearchProgressStepper from "../components/ResearchProgressStepper";
import SavedPapersModal from "../components/SavedPapersModal";
import { useAuth } from "../context/AuthContext";
import { useRateLimitCooldown } from "../hooks/useRateLimitCooldown";
import {
  searchPapers,
  fetchHistory,
  updateHistoryItem,
  deleteHistoryItem,
  fetchSavedPapers,
  fetchSavedPaperUrls,
  toggleSavePaper,
  removeSavedPaper,
  formatApiError,
  submitResearchJob,
  subscribeToJobStream,
  synthesizePapers,
  generatePdfReport,
  downloadPdfUrl,
  downloadPdfBlob,
} from "../services/api";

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
  const [liveJobState, setLiveJobState] = useState(null);
  const [isSynthesisRequested, setIsSynthesisRequested] = useState(false);
  const [synthesisLoading, setSynthesisLoading] = useState(false);
  const [pdfLoading, setPdfLoading] = useState(false);
  const { secondsLeft, isRateLimited, handleRateLimitError } = useRateLimitCooldown();

  // Saved Papers State
  const [savedPapersOpen, setSavedPapersOpen] = useState(false);
  const [savedPapers, setSavedPapers] = useState([]);
  const [savedPaperUrls, setSavedPaperUrls] = useState([]);

  // Mobile drawer state
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  // User menu dropdown state
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const userMenuRef = useRef(null);

  // ---------------------------------------------------------------
  // Saved Papers fetch & handlers
  // ---------------------------------------------------------------
  const loadSavedPapers = useCallback(async () => {
    if (!isAuthenticated) return;
    try {
      const [papersRes, urlsRes] = await Promise.all([
        fetchSavedPapers(),
        fetchSavedPaperUrls(),
      ]);
      setSavedPapers(papersRes.data || []);
      setSavedPaperUrls(urlsRes.data || []);
    } catch (err) {
      console.error("Failed to load saved papers:", err);
    }
  }, [isAuthenticated]);

  const handleToggleSavePaper = async (paper) => {
    if (!isAuthenticated) {
      setError("Please sign in or create an account to bookmark and save papers.");
      return;
    }

    const paperUrl = paper.url;
    const isCurrentlySaved = savedPaperUrls.includes(paperUrl);

    // Optimistic UI toggle
    if (isCurrentlySaved) {
      setSavedPaperUrls((prev) => prev.filter((u) => u !== paperUrl));
      setSavedPapers((prev) => prev.filter((p) => p.url !== paperUrl));
    } else {
      setSavedPaperUrls((prev) => [...prev, paperUrl]);
      setSavedPapers((prev) => [paper, ...prev]);
    }

    try {
      await toggleSavePaper({
        title: paper.title,
        url: paper.url,
        authors: Array.isArray(paper.authors) ? paper.authors : [paper.authors],
        published: paper.published,
        category: paper.category,
        summary: paper.summary,
      });
      loadSavedPapers();
    } catch (err) {
      console.error("Failed to toggle save paper:", err);
      loadSavedPapers();
    }
  };

  const handleRemoveSavedPaper = async (identifier) => {
    setSavedPapers((prev) => prev.filter((p) => p.paper_id !== identifier && p.url !== identifier));
    setSavedPaperUrls((prev) => prev.filter((u) => u !== identifier));

    try {
      await removeSavedPaper(identifier);
      loadSavedPapers();
    } catch (err) {
      console.error("Failed to remove saved paper:", err);
      loadSavedPapers();
    }
  };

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
        title: entry.title || entry.query,
        isPinned: Boolean(entry.is_pinned),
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

  const handleUpdateHistoryItem = async (searchId, data) => {
    setHistory((prev) => {
      const updated = prev.map((item) => {
        if (item.id === searchId) {
          return {
            ...item,
            ...(data.title !== undefined ? { title: data.title } : {}),
            ...(data.isPinned !== undefined ? { isPinned: data.isPinned } : {}),
          };
        }
        return item;
      });
      return [...updated].sort((a, b) => (b.isPinned ? 1 : 0) - (a.isPinned ? 1 : 0));
    });

    if (isAuthenticated) {
      try {
        await updateHistoryItem(searchId, {
          title: data.title,
          is_pinned: data.isPinned,
        });
      } catch (err) {
        console.error("Failed to update history item:", err);
        loadServerHistory();
      }
    }
  };

  const handleDeleteHistoryItem = async (targetSearchId) => {
    setHistory((prev) => prev.filter((item) => item.id !== targetSearchId));

    if (searchId === targetSearchId) {
      setPapers([]);
      setPdfFilename(null);
      setSynthesis(null);
      setOptimizedQuery(null);
      setSearchId(null);
    }

    if (isAuthenticated) {
      try {
        await deleteHistoryItem(targetSearchId);
      } catch (err) {
        console.error("Failed to delete history item:", err);
        loadServerHistory();
      }
    }
  };

  // Sync history on auth state change
  const prevAuthRef = useRef(isAuthenticated);
  useEffect(() => {
    if (authLoading) return;

    if (isAuthenticated) {
      loadServerHistory();
      loadSavedPapers();
    } else if (prevAuthRef.current === true) {
      setHistory([]);
      setSavedPapers([]);
      setSavedPaperUrls([]);
    }
    prevAuthRef.current = isAuthenticated;
  }, [isAuthenticated, authLoading, loadServerHistory, loadSavedPapers]);

  // ---------------------------------------------------------------
  // SDE Async Job Queue & SSE Search handler
  // ---------------------------------------------------------------
  const handleSearch = async ({ query: q, maxResults, generatePdf = false, generateSynthesis = false }) => {
    const cleanQ = (q || query).trim();
    if (!cleanQ) return;

    setIsSynthesisRequested(!!generateSynthesis);
    setSearchLoading(true);
    setSynthesis(null);
    setPdfFilename(null);
    setError("");
    setLiveJobState({
      stage: "PLANNING",
      progress: 10,
      message: "Submitting research task to distributed worker queue...",
    });

    try {
      // 1. Submit async research job (< 50ms gateway latency)
      const jobRes = await submitResearchJob({
        query: cleanQ,
        max_results: maxResults || 3,
        generate_pdf: !!generatePdf,
        generate_synthesis: !!generateSynthesis,
      });

      const jobId = jobRes.data?.job_id;
      if (!jobId) {
        throw new Error("Job ID missing from server response");
      }

      // 2. Subscribe to real-time Server-Sent Events stream
      subscribeToJobStream(
        jobId,
        (progressData) => {
          setLiveJobState({
            stage: progressData.stage || "RUNNING",
            progress: progressData.progress || 25,
            message: progressData.message || "Executing research pipeline...",
          });
        },
        (completeData) => {
          const result = completeData.result || {};
          const paperList = (result.papers || []).map((p, idx) => ({
            id: idx + 1,
            ...p,
          }));

          // Visual completion state: show 100% green checkmark before smooth transition
          setLiveJobState({
            stage: "PERSISTING",
            progress: 100,
            message: "Research complete! Rendering synthesized insights...",
          });

          setTimeout(() => {
            setPapers(paperList);
            setPdfFilename(result.pdf_filename || null);
            setSynthesis(result.synthesis || null);
            setOptimizedQuery(result.optimized_query || null);
            setExecutionTrace(result.execution_trace || null);
            setSearchId(result.search_id || null);
            setLiveJobState(null);
            setSearchLoading(false);

            if (paperList.length === 0) {
              setError("No arXiv papers matched your query. Please try different keywords or a broader research topic.");
            }
          }, 400);

          if (isAuthenticated) {
            loadServerHistory();
          }
        },
        (errData) => {
          setError(errData?.error || "Research job failed. Please try again.");
          setLiveJobState(null);
          setSearchLoading(false);
        }
      );
    } catch (err) {
      if (handleRateLimitError(err)) {
        setLiveJobState(null);
        setSearchLoading(false);
        return;
      }
      // Graceful fallback to legacy synchronous endpoint
      try {
        const res = await searchPapers({
          query: cleanQ,
          max_results: maxResults || 3,
          generate_pdf: !!generatePdf,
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
        }
      } catch (fallbackErr) {
        if (!handleRateLimitError(fallbackErr)) {
          setError(formatApiError(fallbackErr, "Failed to complete research search."));
        }
      } finally {
        setLiveJobState(null);
        setSearchLoading(false);
      }
    }
  };

  // ---------------------------------------------------------------
  // On-Demand Meta-Synthesis for already retrieved papers
  // ---------------------------------------------------------------
  const handleOnDemandSynthesis = async () => {
    if (!papers || papers.length === 0) return;
    setSynthesisLoading(true);
    setError("");
    try {
      const res = await synthesizePapers({
        query: optimizedQuery || query,
        papers: papers,
        search_id: searchId,
        generate_pdf: false,
      });
      if (res.data?.synthesis) {
        setSynthesis(res.data.synthesis);
      }
      if (res.data?.pdf_filename) {
        setPdfFilename(res.data.pdf_filename);
      }
      if (searchId) {
        setHistory((prev) =>
          prev.map((item) =>
            item.id === searchId
              ? {
                  ...item,
                  synthesis: res.data?.synthesis || item.synthesis,
                  pdfFilename: res.data?.pdf_filename || item.pdfFilename,
                }
              : item
          )
        );
      }
    } catch (err) {
      console.error("On-demand synthesis failed:", err);
      if (!handleRateLimitError(err)) {
        setError(formatApiError(err) || "Failed to generate cross-paper synthesis.");
      }
    } finally {
      setSynthesisLoading(false);
    }
  };

  // ---------------------------------------------------------------
  // On-Demand PDF Report Compilation
  // ---------------------------------------------------------------
  const handleOnDemandPdf = async () => {
    if (!papers || papers.length === 0) return;
    setPdfLoading(true);
    setError("");
    try {
      const res = await generatePdfReport({
        query: query || optimizedQuery,
        papers: papers,
        synthesis: synthesis || null,
        search_id: searchId,
      });
      if (res.data?.pdf_filename) {
        setPdfFilename(res.data.pdf_filename);
        if (searchId) {
          setHistory((prev) =>
            prev.map((item) =>
              item.id === searchId
                ? {
                    ...item,
                    pdfFilename: res.data.pdf_filename,
                  }
                : item
            )
          );
        }
      }
    } catch (err) {
      console.error("On-demand PDF compilation failed:", err);
      if (!handleRateLimitError(err)) {
        setError(formatApiError(err) || "Failed to compile PDF research briefing.");
      }
    } finally {
      setPdfLoading(false);
    }
  };

  // Support URL ?q=... query param on initial load
  const initialParamProcessed = useRef(false);
  useEffect(() => {
    const qParam = searchParams.get("q");
    if (qParam && !initialParamProcessed.current) {
      initialParamProcessed.current = true;
      setQuery(qParam);
      handleSearch({ query: qParam, maxResults: 3 });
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

        {/* Right Nav: Home link + Saved Papers + Profile */}
        <div className="flex items-center gap-2 sm:gap-3">
          <Link
            to="/"
            className="text-xs font-medium text-dark-secondary hover:text-dark-primary px-2.5 py-1.5 rounded-lg hover:bg-dark-card transition-colors"
          >
            Home
          </Link>

          {isAuthenticated && (
            <button
              type="button"
              onClick={() => setSavedPapersOpen(true)}
              className="flex items-center gap-1.5 text-xs font-medium text-dark-secondary hover:text-dark-primary px-2.5 py-1.5 rounded-xl border border-dark-border bg-dark-card hover:bg-dark-card-hover transition-colors shadow-xs"
              title="View Bookmarked Papers"
            >
              <Bookmark className="w-3.5 h-3.5 text-indigo-400" />
              <span className="hidden sm:inline">Saved</span>
              {savedPapers.length > 0 && (
                <span className="px-1.5 py-0.5 text-[10px] font-bold rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                  {savedPapers.length}
                </span>
              )}
            </button>
          )}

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
                {user?.avatar_url ? (
                  <img
                    src={user.avatar_url}
                    alt={displayName}
                    className="w-6 h-6 rounded-lg object-cover border border-indigo-500/40"
                  />
                ) : (
                  <span className="w-6 h-6 rounded-lg bg-indigo-600 text-white flex items-center justify-center text-[11px] font-bold">
                    {userInitials}
                  </span>
                )}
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

                  <Link
                    to="/settings"
                    role="menuitem"
                    onClick={() => setUserMenuOpen(false)}
                    className="w-full flex items-center gap-2.5 px-4 py-2.5 text-dark-secondary hover:bg-dark-card-hover hover:text-indigo-400 transition-colors font-medium text-left"
                  >
                    <Settings className="w-4 h-4 text-dark-muted" />
                    <span>Account Settings</span>
                  </Link>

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
            isAuthenticated={isAuthenticated}
            setPapers={setPapers}
            setPdfFilename={setPdfFilename}
            setQuery={setQuery}
            setSynthesis={setSynthesis}
            setOptimizedQuery={setOptimizedQuery}
            setSearchId={setSearchId}
            loading={historyLoading}
            onUpdateItem={handleUpdateHistoryItem}
            onDeleteItem={handleDeleteHistoryItem}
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
                  isAuthenticated={isAuthenticated}
                  setPapers={setPapers}
                  setPdfFilename={setPdfFilename}
                  setQuery={setQuery}
                  setSynthesis={setSynthesis}
                  setOptimizedQuery={setOptimizedQuery}
                  setSearchId={setSearchId}
                  loading={historyLoading}
                  onUpdateItem={handleUpdateHistoryItem}
                  onDeleteItem={handleDeleteHistoryItem}
                  onItemClick={() => setMobileDrawerOpen(false)}
                />
              </div>
            </div>
          </div>
        )}

        {/* Main Content Canvas (Only this element scrolls) */}
        <main className="flex-1 h-full overflow-y-auto px-4 sm:px-8 py-8 sm:py-10">
          <div className="max-w-4xl mx-auto space-y-8">
            {/* AI Rate Limit Cooldown Warning Banner */}
            {isRateLimited && (
              <div
                role="alert"
                className="flex items-center justify-between rounded-2xl border border-amber-500/30 bg-amber-500/10 px-5 py-3.5 text-sm text-amber-200 shadow-md animate-fade-in"
              >
                <div className="flex items-center gap-3">
                  <Clock className="w-5 h-5 text-amber-400 shrink-0 animate-pulse" />
                  <span>
                    AI rate limit reached. Cooling down for{" "}
                    <strong className="font-mono text-amber-300 font-bold text-base">
                      {secondsLeft}s
                    </strong>
                    …
                  </span>
                </div>
                <span className="text-[11px] font-mono font-medium text-amber-400/90 bg-amber-500/20 px-2.5 py-1 rounded-lg border border-amber-500/30">
                  Auto-unlocking
                </span>
              </div>
            )}

            {/* Search Input Section */}
            <SearchBar
              query={query}
              setQuery={setQuery}
              onSearch={handleSearch}
              loading={searchLoading}
              disabled={isRateLimited}
              disabledText={`Rate Limit Cooldown (${secondsLeft}s)`}
            />

            {/* Real-time Asynchronous Research Agent Progress Stepper */}
            {searchLoading && liveJobState && (
              <ResearchProgressStepper
                stage={liveJobState.stage}
                progress={liveJobState.progress}
                message={liveJobState.message}
                includeSynthesis={isSynthesisRequested}
              />
            )}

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

            {/* Clean Initial Canvas when no search is active */}
            {papers.length === 0 && !searchLoading && (
              <div className="py-24 text-center select-none pointer-events-none">
                <p className="text-xs text-dark-muted font-mono tracking-wide">
                  Type any scientific topic, paper title, or arXiv query above to begin exploration.
                </p>
              </div>
            )}

            {/* Research Intelligence Action Toolbar (Rendered whenever papers are loaded) */}
            {papers.length > 0 && !searchLoading && (
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-2xl border border-dark-border bg-dark-card shadow-lg animate-fade-in">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-xl bg-indigo-950/60 border border-indigo-800/40 flex items-center justify-center text-indigo-400 shrink-0">
                    <Sparkles className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-xs font-semibold text-dark-primary flex items-center gap-2">
                      <span>Research Actions</span>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-300 border border-indigo-500/20">
                        {papers.length} Papers Retrieved
                      </span>
                    </h3>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  {/* Synthesis Button or Badge */}
                  {!synthesis ? (
                    <button
                      type="button"
                      onClick={handleOnDemandSynthesis}
                      disabled={synthesisLoading || isRateLimited}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 text-white font-medium text-xs shadow-sm shadow-indigo-950 transition-all disabled:opacity-50 cursor-pointer"
                    >
                      {synthesisLoading ? (
                        <>
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          <span>Synthesizing Literature…</span>
                        </>
                      ) : (
                        <>
                          <Sparkles className="w-3.5 h-3.5" />
                          <span>Generate Meta-Synthesis</span>
                        </>
                      )}
                    </button>
                  ) : (
                    <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-950/40 border border-indigo-800/40 text-indigo-300 text-xs font-medium">
                      <CheckCircle2 className="w-3.5 h-3.5 text-indigo-400" />
                      <span>Synthesis Generated</span>
                    </div>
                  )}

                  {/* PDF Compile Button or Download Link */}
                  {!pdfFilename ? (
                    <button
                      type="button"
                      onClick={handleOnDemandPdf}
                      disabled={pdfLoading || isRateLimited}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 active:bg-slate-900 border border-slate-700 text-slate-200 font-medium text-xs transition-all disabled:opacity-50 cursor-pointer"
                    >
                      {pdfLoading ? (
                        <>
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          <span>Compiling PDF…</span>
                        </>
                      ) : (
                        <>
                          <FileText className="w-3.5 h-3.5 text-indigo-400" />
                          <span>Compile PDF Report</span>
                        </>
                      )}
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        try {
                          downloadPdfBlob(pdfFilename, query || optimizedQuery);
                        } catch (err) {
                          console.error("PDF download failed:", err);
                          window.open(downloadPdfUrl(pdfFilename), "_blank");
                        }
                      }}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 active:bg-emerald-700 text-white font-medium text-xs shadow-sm shadow-emerald-950 transition-colors cursor-pointer"
                    >
                      <FileDown className="w-3.5 h-3.5" />
                      <span>Download Report (PDF)</span>
                    </button>
                  )}
                </div>
              </div>
            )}

            {/* Comparative Synthesis Card (Rendered when synthesis data is present) */}
            {synthesis && (
              <SynthesisCard
                synthesis={synthesis}
                optimizedQuery={optimizedQuery}
                executionTrace={executionTrace}
              />
            )}

            {/* Paper Results Section */}
            {papers.length > 0 && (
              <PaperList
                papers={papers}
                pdfFilename={pdfFilename}
                savedPaperUrls={savedPaperUrls}
                onToggleSave={isAuthenticated ? handleToggleSavePaper : null}
              />
            )}
          </div>
        </main>
      </div>

      {/* Saved Papers Slide-over Drawer */}
      <SavedPapersModal
        isOpen={savedPapersOpen}
        onClose={() => setSavedPapersOpen(false)}
        savedPapers={savedPapers}
        onRemovePaper={handleRemoveSavedPaper}
      />
    </div>
  );
}
