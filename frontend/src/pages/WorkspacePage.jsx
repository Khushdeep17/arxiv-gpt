import React, { useState, useEffect, useCallback, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  BookOpen,
  Menu,
  X,
  LogOut,
  ChevronDown,
  Settings,
  Bookmark,
  ShieldCheck,
} from "lucide-react";

import SearchBar from "../components/SearchBar";
import PaperList from "../components/PaperList";
import SynthesisCard from "../components/SynthesisCard";
import HistorySidebar from "../components/HistorySidebar";
import ResearchProgressStepper from "../components/ResearchProgressStepper";
import SavedPapersModal from "../components/SavedPapersModal";
import AdminDashboardModal from "../components/AdminDashboardModal";
import ResearchActionsBar, {
  RateLimitBanner,
  ErrorAlertBanner,
} from "../components/ResearchActionsBar";
import { useAuth } from "../context/AuthContext";
import { useRateLimitCooldown } from "../hooks/useRateLimitCooldown";
import {
  usePaperOperations,
  applyDeepDiveToPaper,
  applyVersionSwitchToPaper,
  isSamePaper,
} from "../hooks/usePaperOperations";
import {
  tokenStorage,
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
  const [searchId, setSearchId] = useState(null);
  const [searchLoading, setSearchLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState([]);
  const [liveJobState, setLiveJobState] = useState(null);
  const [isSynthesisRequested, setIsSynthesisRequested] = useState(false);
  const [synthesisLoading, setSynthesisLoading] = useState(false);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfDownloading, setPdfDownloading] = useState(false);
  const { secondsLeft, isRateLimited, handleRateLimitError } = useRateLimitCooldown();
  const { deepDivingUrl, runDeepDive } = usePaperOperations({
    handleRateLimitError,
    onError: setError,
  });

  // Saved Papers & Admin Dashboard Modal State
  const [savedPapersOpen, setSavedPapersOpen] = useState(false);
  const [savedPapersLoading, setSavedPapersLoading] = useState(false);
  const [savedPapers, setSavedPapers] = useState([]);
  const [savedPaperUrls, setSavedPaperUrls] = useState([]);
  const [adminModalOpen, setAdminModalOpen] = useState(false);

  // Mobile drawer state & user menu state
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [avatarLoadFailed, setAvatarLoadFailed] = useState(false);
  const userMenuRef = useRef(null);
  const activeStreamCleanupRef = useRef(null);
  const completionTimeoutRef = useRef(null);

  useEffect(() => {
    setAvatarLoadFailed(false);
  }, [user?.avatar_url]);

  const clearActiveStream = useCallback(() => {
    if (activeStreamCleanupRef.current) {
      activeStreamCleanupRef.current();
      activeStreamCleanupRef.current = null;
    }
    if (completionTimeoutRef.current) {
      clearTimeout(completionTimeoutRef.current);
      completionTimeoutRef.current = null;
    }
  }, []);

  useEffect(() => clearActiveStream, [clearActiveStream]);

  // ---------------------------------------------------------------
  // Saved Papers fetch & handlers
  // ---------------------------------------------------------------
  const loadSavedPapers = useCallback(async ({ showSpinner = false } = {}) => {
    if (!isAuthenticated || !tokenStorage.get()) return;
    if (showSpinner) setSavedPapersLoading(true);
    try {
      const [papersRes, urlsRes] = await Promise.all([
        fetchSavedPapers(),
        fetchSavedPaperUrls(),
      ]);
      setSavedPapers(papersRes.data || []);
      setSavedPaperUrls(urlsRes.data || []);
    } catch (err) {
      if (err?.response?.status !== 401) {
        console.error("Failed to load saved papers:", err);
      }
    } finally {
      if (showSpinner) setSavedPapersLoading(false);
    }
  }, [isAuthenticated]);

  const handleToggleSavePaper = async (paper) => {
    if (!isAuthenticated || !tokenStorage.get()) {
      setError("Please sign in or create an account to bookmark and save papers.");
      return;
    }

    const paperUrl = paper.url;
    const isCurrentlySaved = savedPaperUrls.includes(paperUrl);

    if (isCurrentlySaved) {
      setSavedPaperUrls((prev) => prev.filter((u) => u !== paperUrl));
      setSavedPapers((prev) => prev.filter((p) => !isSamePaper(p, paper)));
    } else {
      setSavedPaperUrls((prev) => [...prev, paperUrl]);
      setSavedPapers((prev) => [paper, ...prev]);
    }

    try {
      await toggleSavePaper({
        title: paper.title,
        url: paper.url,
        authors: Array.isArray(paper.authors) ? paper.authors : [paper.authors].filter(Boolean),
        published: paper.published,
        category: paper.category,
        summary: paper.summary,
        abstract: paper.abstract,
        analysis_source: paper.analysis_source,
      });
      loadSavedPapers();
    } catch (err) {
      if (err?.response?.status === 401) {
        setError("Your session expired. Please sign in again to save papers.");
        return;
      }
      console.error("Failed to toggle save paper:", err);
      loadSavedPapers();
    }
  };

  const handleRemoveSavedPaper = async (paperOrId) => {
    const isObj = typeof paperOrId === "object" && paperOrId !== null;
    const identifier = isObj ? paperOrId.paper_id || paperOrId.url : paperOrId;
    const targetUrl = isObj ? paperOrId.url : paperOrId;

    setSavedPapers((prev) =>
      prev.filter((p) =>
        isObj ? !isSamePaper(p, paperOrId) : p.paper_id !== identifier && p.url !== identifier
      )
    );
    if (targetUrl) {
      setSavedPaperUrls((prev) => prev.filter((u) => u !== targetUrl && u !== identifier));
    }

    try {
      await removeSavedPaper(identifier);
      loadSavedPapers();
    } catch (err) {
      if (err?.response?.status === 401) {
        setError("Your session expired. Please sign in again.");
        return;
      }
      console.error("Failed to remove saved paper:", err);
      loadSavedPapers();
    }
  };

  // ---------------------------------------------------------------
  // Server-side history fetch for authenticated users
  // ---------------------------------------------------------------
  const loadServerHistory = useCallback(async () => {
    if (!tokenStorage.get()) return;
    setHistoryLoading(true);
    try {
      const res = await fetchHistory();
      const entries = (res.data || []).map((entry) => ({
        id: entry.id,
        query: entry.query,
        title: entry.title || entry.query,
        isPinned: Boolean(entry.is_pinned),
        timestamp: entry.timestamp,
        pdfFilename: entry.pdfFilename || entry.pdf_filename || null,
        synthesis: entry.synthesis || null,
        optimizedQuery: entry.optimized_query || null,
        papers: Array.isArray(entry.papers) ? entry.papers : [],
      }));
      setHistory(entries);
    } catch {
      // Keep existing local state on network/auth error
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
      clearActiveStream();
      setQuery("");
      setPapers([]);
      setPdfFilename(null);
      setSynthesis(null);
      setOptimizedQuery(null);
      setSearchId(null);
      setIsSynthesisRequested(false);
      setError("");
    }

    if (isAuthenticated) {
      try {
        await deleteHistoryItem(targetSearchId);
      } catch (err) {
        console.error("Failed to delete history item:", err);
        setError(formatApiError(err, "Failed to delete search history."));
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

  const handleNewResearch = useCallback(() => {
    clearActiveStream();
    setSearchLoading(false);
    setLiveJobState(null);
    setError("");
    document.getElementById("search-input")?.focus();
  }, [clearActiveStream]);

  const handleCancelSearch = useCallback(() => {
    clearActiveStream();
    setSearchLoading(false);
    setLiveJobState(null);
  }, [clearActiveStream]);

  // ---------------------------------------------------------------
  // SDE Async Job Queue & SSE Search handler
  // ---------------------------------------------------------------
  const handleSearch = async ({
    query: q,
    maxResults,
    sortBy = "relevance",
    dateRange = "all",
    sort_by,
    date_range,
    generatePdf = false,
    generateSynthesis = false,
  }) => {
    const cleanQ = (q || query).trim();
    if (!cleanQ) return;

    const resolvedSort = sort_by || sortBy || "relevance";
    const resolvedRange = date_range || dateRange || "all";

    setIsSynthesisRequested(!!generateSynthesis);
    setSearchLoading(true);
    setSynthesis(null);
    setPdfFilename(null);
    setError("");
    clearActiveStream();

    setLiveJobState({
      stage: "PLANNING",
      progress: 10,
      message: "Starting research search...",
    });

    try {
      // 1. Submit async research job (< 50ms gateway latency)
      const jobRes = await submitResearchJob({
        query: cleanQ,
        max_results: maxResults || 3,
        sort_by: resolvedSort,
        date_range: resolvedRange,
        generate_pdf: !!generatePdf,
        generate_synthesis: !!generateSynthesis,
      });

      const jobId = jobRes.data?.job_id;
      if (!jobId) {
        throw new Error("Job ID missing from server response");
      }

      // 2. Subscribe to real-time Server-Sent Events stream
      activeStreamCleanupRef.current = subscribeToJobStream(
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

          completionTimeoutRef.current = setTimeout(() => {
            completionTimeoutRef.current = null;
            setPapers(paperList);
            setPdfFilename(result.pdf_filename || null);
            setSynthesis(result.synthesis || null);
            setOptimizedQuery(result.optimized_query || null);
            setSearchId(result.search_id || null);
            setLiveJobState(null);
            setSearchLoading(false);

            if (paperList.length === 0) {
              setError("No arXiv papers matched your query. Please try different keywords or a broader research topic.");
            }
          }, 400);

          if (isAuthenticated && tokenStorage.get()) {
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
          sort_by: resolvedSort,
          date_range: resolvedRange,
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
        query: query || optimizedQuery,
        papers: papers,
        search_id: searchId,
        generate_pdf: Boolean(pdfFilename),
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

  // ---------------------------------------------------------------
  // Individual Paper Deep Dive & Two-Way Version Switcher
  // ---------------------------------------------------------------
  const handleDeepDivePaper = (paper) => {
    runDeepDive(paper, (updatedSummary, updatedSource) => {
      const upgradePaperRecord = (p) =>
        isSamePaper(p, paper)
          ? applyDeepDiveToPaper(p, updatedSummary, updatedSource)
          : p;

      setPapers((prev) => prev.map(upgradePaperRecord));
      setSavedPapers((prev) => prev.map(upgradePaperRecord));
      setPdfFilename(null);
      setHistory((prev) =>
        prev.map((entry) => ({
          ...entry,
          papers: Array.isArray(entry.papers)
            ? entry.papers.map(upgradePaperRecord)
            : entry.papers,
        }))
      );
    });
  };

  const handleSwitchPaperVersion = useCallback((paper, targetSource) => {
    if (!paper?.url) return;
    const switchRecord = (p) =>
      isSamePaper(p, paper) ? applyVersionSwitchToPaper(p, targetSource) : p;

    setPapers((prev) => prev.map(switchRecord));
    setSavedPapers((prev) => prev.map(switchRecord));
    setPdfFilename(null);
    setHistory((prev) =>
      prev.map((entry) => ({
        ...entry,
        papers: Array.isArray(entry.papers) ? entry.papers.map(switchRecord) : entry.papers,
      }))
    );
  }, []);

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

  // Close user menu dropdown on outside click
  useEffect(() => {
    if (!userMenuOpen) return undefined;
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
      <header className="h-14 shrink-0 bg-dark-sidebar/95 backdrop-blur-md border-b border-dark-border-subtle px-4 sm:px-6 flex items-center justify-between z-30 shadow-sm">
        <div className="flex items-center gap-3">
          {/* Mobile History Drawer Toggle */}
          <button
            type="button"
            onClick={() => setMobileDrawerOpen(true)}
            className="md:hidden p-1.5 min-h-[36px] min-w-[36px] flex items-center justify-center rounded-xl text-dark-secondary hover:text-dark-primary hover:bg-dark-card transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
            aria-label="Open history sidebar"
          >
            <Menu className="w-5 h-5" />
          </button>

          <Link
            to="/"
            className="flex items-center gap-2.5 group rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
          >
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

        {/* Right Nav: Home link + Saved Papers drawer trigger + Profile */}
        <div className="flex items-center gap-2 sm:gap-3">
          <Link
            to="/"
            className="hidden sm:inline-block text-xs font-medium text-dark-secondary hover:text-dark-primary px-2.5 py-1.5 rounded-lg hover:bg-dark-card transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
          >
            Home
          </Link>

          {isAuthenticated && user?.role === "admin" && (
            <button
              type="button"
              onClick={() => setAdminModalOpen(true)}
              className="flex items-center gap-1.5 text-xs font-semibold text-amber-300 hover:text-amber-200 px-2.5 py-1.5 rounded-xl border border-amber-500/30 bg-amber-950/30 hover:bg-amber-900/40 transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 cursor-pointer"
              title="Open Admin System Dashboard"
            >
              <ShieldCheck className="w-3.5 h-3.5 text-amber-400" />
              <span>Admin</span>
            </button>
          )}

          {isAuthenticated && (
            <button
              type="button"
              onClick={() => {
                setSavedPapersOpen(true);
                if (savedPapers.length === 0) {
                  loadSavedPapers({ showSpinner: true });
                }
              }}
              className="flex items-center gap-1.5 text-xs font-medium text-dark-secondary hover:text-dark-primary px-2.5 py-1.5 rounded-xl border border-dark-border bg-dark-card hover:bg-dark-card-hover transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 cursor-pointer"
              title="Open Saved Papers Sidebar"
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
                onClick={() => setUserMenuOpen((prev) => !prev)}
                className="flex items-center gap-2 pl-2 pr-2.5 py-1 rounded-xl border border-dark-border hover:border-slate-700
                           bg-dark-card hover:bg-dark-card-hover transition-colors text-xs font-semibold text-dark-secondary hover:text-dark-primary shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 cursor-pointer"
                aria-expanded={userMenuOpen}
                aria-haspopup="menu"
              >
                {user?.avatar_url && !avatarLoadFailed ? (
                  <img
                    src={user.avatar_url}
                    alt={displayName}
                    onError={() => setAvatarLoadFailed(true)}
                    className="w-6 h-6 rounded-lg object-cover border border-dark-border shrink-0"
                  />
                ) : (
                  <span className="w-6 h-6 rounded-lg bg-indigo-600 text-white flex items-center justify-center text-[11px] font-bold shrink-0">
                    {userInitials}
                  </span>
                )}
                <span className="max-w-[120px] truncate hidden sm:inline text-dark-primary">
                  {displayName}
                </span>
                <ChevronDown
                  className={`w-3.5 h-3.5 text-dark-muted transition-transform ${
                    userMenuOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {userMenuOpen && (
                <div
                  role="menu"
                  className="absolute right-0 mt-2 w-56 rounded-2xl bg-dark-card border border-dark-border shadow-2xl py-1.5 z-40 text-xs animate-fadeIn"
                >
                  <div className="px-4 py-3 border-b border-dark-border-subtle flex items-center gap-2.5">
                    {user?.avatar_url && !avatarLoadFailed ? (
                      <img
                        src={user.avatar_url}
                        alt={displayName}
                        onError={() => setAvatarLoadFailed(true)}
                        className="w-8 h-8 rounded-lg object-cover border border-dark-border shrink-0"
                      />
                    ) : (
                      <span className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center text-xs font-bold shrink-0">
                        {userInitials}
                      </span>
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <p className="font-semibold text-dark-primary truncate">
                          {user?.full_name || "Signed in"}
                        </p>
                        {user?.role === "admin" && (
                          <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 shrink-0">
                            Admin
                          </span>
                        )}
                      </div>
                      <p className="text-dark-muted truncate text-[11px] mt-0.5">
                        {user?.email}
                      </p>
                    </div>
                  </div>

                  {user?.role === "admin" && (
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setUserMenuOpen(false);
                        setAdminModalOpen(true);
                      }}
                      className="w-full flex items-center gap-2.5 px-4 py-2.5 text-amber-300 hover:bg-dark-card-hover hover:text-amber-200 transition-colors font-medium text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-amber-500 cursor-pointer"
                    >
                      <ShieldCheck className="w-4 h-4 text-amber-400" />
                      <span>Admin Dashboard</span>
                    </button>
                  )}

                  <Link
                    to="/settings"
                    role="menuitem"
                    onClick={() => setUserMenuOpen(false)}
                    className="w-full flex items-center gap-2.5 px-4 py-2.5 text-dark-secondary hover:bg-dark-card-hover hover:text-indigo-400 transition-colors font-medium text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-500"
                  >
                    <Settings className="w-4 h-4 text-dark-muted" />
                    <span>Account Settings</span>
                  </Link>

                  <button
                    type="button"
                    role="menuitem"
                    onClick={handleLogout}
                    className="w-full flex items-center gap-2.5 px-4 py-2.5 text-dark-secondary hover:bg-dark-card-hover hover:text-rose-400 transition-colors font-medium text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-rose-500 cursor-pointer"
                  >
                    <LogOut className="w-4 h-4 text-dark-muted" />
                    <span>Sign out</span>
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <Link
                to="/login"
                className="px-3 py-1.5 rounded-xl text-xs font-semibold text-dark-secondary hover:text-dark-primary hover:bg-dark-subtle transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              >
                Sign in
              </Link>
              <Link
                to="/register"
                className="px-3 py-1.5 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-sm shadow-indigo-950 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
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
            activeSearchId={searchId}
            setPapers={setPapers}
            setPdfFilename={setPdfFilename}
            setQuery={setQuery}
            setSynthesis={setSynthesis}
            setOptimizedQuery={setOptimizedQuery}
            setSearchId={setSearchId}
            loading={historyLoading}
            onNewResearch={handleNewResearch}
            onUpdateItem={handleUpdateHistoryItem}
            onDeleteItem={handleDeleteHistoryItem}
            onDownloadError={(msg) => setError(msg)}
          />
        </div>

        {/* Mobile History Drawer Overlay */}
        {mobileDrawerOpen && (
          <div className="fixed inset-0 z-50 md:hidden flex">
            {/* Backdrop */}
            <div
              className="fixed inset-0 bg-black/70 backdrop-blur-sm transition-opacity"
              onClick={() => setMobileDrawerOpen(false)}
            />

            {/* Slide-in Panel */}
            <div className="relative w-72 max-w-[80vw] bg-dark-sidebar h-full shadow-2xl flex flex-col z-10 border-r border-dark-border">
              <div className="p-3 border-b border-dark-border-subtle flex items-center justify-between">
                <span className="text-xs font-bold text-dark-primary">Research History</span>
                <button
                  type="button"
                  onClick={() => setMobileDrawerOpen(false)}
                  className="p-1.5 min-h-[36px] min-w-[36px] flex items-center justify-center rounded-lg text-dark-muted hover:text-dark-primary hover:bg-dark-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
                  aria-label="Close drawer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="flex-1 overflow-hidden">
                <HistorySidebar
                  history={history}
                  isAuthenticated={isAuthenticated}
                  activeSearchId={searchId}
                  setPapers={setPapers}
                  setPdfFilename={setPdfFilename}
                  setQuery={setQuery}
                  setSynthesis={setSynthesis}
                  setOptimizedQuery={setOptimizedQuery}
                  setSearchId={setSearchId}
                  loading={historyLoading}
                  onNewResearch={handleNewResearch}
                  onUpdateItem={handleUpdateHistoryItem}
                  onDeleteItem={handleDeleteHistoryItem}
                  onDownloadError={(msg) => setError(msg)}
                  onItemClick={() => setMobileDrawerOpen(false)}
                />
              </div>
            </div>
          </div>
        )}

        {/* Main Content Canvas (Only this element scrolls) */}
        <main className="flex-1 h-full overflow-y-auto px-4 sm:px-8 py-8 sm:py-10">
          <div className="max-w-4xl mx-auto space-y-8">
            <h1 className="sr-only">arXiv-GPT Research Workspace</h1>
            <RateLimitBanner isRateLimited={isRateLimited} secondsLeft={secondsLeft} />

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
                onCancel={handleCancelSearch}
              />
            )}

            <ErrorAlertBanner error={error} onDismiss={() => setError("")} />

            {/* Clean Initial Canvas when no search is active */}
            {papers.length === 0 && !searchLoading && !error && (
              <div className="rounded-2xl border border-dark-border-subtle bg-dark-card/40 p-6 sm:p-7">
                <p className="text-xs font-semibold uppercase tracking-wider text-dark-muted text-center mb-5">
                  How it works
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-left">
                  <div className="p-4 rounded-xl bg-dark-inset/60 border border-dark-border-subtle space-y-1.5">
                    <span className="text-xs font-bold text-indigo-400">1. Search by topic</span>
                    <p className="text-xs text-dark-secondary leading-relaxed">
                      Ask a research question and filter papers from 30 days up to 3 years.
                    </p>
                  </div>
                  <div className="p-4 rounded-xl bg-dark-inset/60 border border-dark-border-subtle space-y-1.5">
                    <span className="text-xs font-bold text-sky-400">2. Review takeaways</span>
                    <p className="text-xs text-dark-secondary leading-relaxed">
                      Scan executive TL;DRs, methods, findings, and copy BibTeX citations.
                    </p>
                  </div>
                  <div className="p-4 rounded-xl bg-dark-inset/60 border border-dark-border-subtle space-y-1.5">
                    <span className="text-xs font-bold text-emerald-400">3. Synthesize &amp; export</span>
                    <p className="text-xs text-dark-secondary leading-relaxed">
                      Compare study consensus and download a clean PDF reading brief.
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* Research Intelligence Action Toolbar (Rendered whenever papers are loaded) */}
            {papers.length > 0 && !searchLoading && (
              <ResearchActionsBar
                title="Research Actions"
                badgeText={`${papers.length} Papers Retrieved`}
                synthesis={synthesis}
                synthesisLoading={synthesisLoading}
                onSynthesize={handleOnDemandSynthesis}
                pdfFilename={pdfFilename}
                pdfLoading={pdfLoading}
                pdfDownloading={pdfDownloading}
                onCompilePdf={handleOnDemandPdf}
                onDownloadPdf={async () => {
                  setPdfDownloading(true);
                  try {
                    await downloadPdfBlob(pdfFilename, query || optimizedQuery);
                  } catch (err) {
                    console.error("PDF download failed:", err);
                    setError(formatApiError(err, "Failed to download PDF report."));
                  } finally {
                    setPdfDownloading(false);
                  }
                }}
                isRateLimited={isRateLimited}
              />
            )}

            {/* Comparative Synthesis Card (Rendered when synthesis data is present) */}
            {synthesis && <SynthesisCard synthesis={synthesis} />}

            {/* Paper Results Section */}
            {papers.length > 0 && (
              <PaperList
                papers={papers}
                savedPaperUrls={savedPaperUrls}
                onToggleSave={handleToggleSavePaper}
                onDeepDive={handleDeepDivePaper}
                onSwitchVersion={handleSwitchPaperVersion}
                deepDivingUrl={deepDivingUrl}
                deepDiveDisabled={isRateLimited}
              />
            )}
          </div>
        </main>
      </div>

      {/* Saved Papers Right Slide-over Sidebar */}
      <SavedPapersModal
        isOpen={savedPapersOpen}
        onClose={() => setSavedPapersOpen(false)}
        savedPapers={savedPapers}
        loading={savedPapersLoading}
        onRemovePaper={handleRemoveSavedPaper}
        onSwitchVersion={handleSwitchPaperVersion}
      />

      {/* Admin System Stats Modal (RBAC role === 'admin') */}
      <AdminDashboardModal
        isOpen={adminModalOpen}
        onClose={() => setAdminModalOpen(false)}
      />
    </div>
  );
}
