import React, { useState, useEffect, useCallback } from "react";
import {
  ShieldCheck,
  X,
  Users,
  Search,
  Bookmark,
  Database,
  RefreshCw,
  Loader2,
  AlertCircle,
  Activity,
} from "lucide-react";
import { fetchAdminStats, formatApiError } from "../services/api";

export default function AdminDashboardModal({ isOpen, onClose }) {
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadStats = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchAdminStats();
      setStats(res.data);
    } catch (err) {
      setError(formatApiError(err, "Failed to load admin metrics."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isOpen) return undefined;
    loadStats();

    const handleKeyDown = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, loadStats, onClose]);

  if (!isOpen) return null;

  const cacheMetrics = stats?.cache_metrics || {};
  const redisInfo = stats?.redis_info || {};
  const usersByRole = stats?.users_by_role || {};

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="admin-dashboard-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 animate-fadeIn"
    >
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/75 backdrop-blur-sm transition-opacity"
        onClick={onClose}
      />

      {/* Modal Panel */}
      <div className="relative w-full max-w-2xl bg-dark-canvas border border-dark-border rounded-2xl shadow-2xl overflow-hidden z-10 text-dark-primary">
        {/* Header */}
        <div className="px-6 py-4 border-b border-dark-border-subtle bg-dark-sidebar/95 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-500/10 border border-amber-500/25 flex items-center justify-center text-amber-400">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h2
                id="admin-dashboard-title"
                className="text-base font-bold text-dark-primary leading-tight flex items-center gap-2"
              >
                <span>Admin System Overview</span>
                <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30">
                  RBAC Protected
                </span>
              </h2>
              <p className="text-[11px] text-dark-secondary">
                Live platform usage, Redis connectivity, and cache performance
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={loadStats}
              disabled={loading}
              aria-label="Refresh admin stats"
              className="min-h-[36px] min-w-[36px] flex items-center justify-center p-1.5 rounded-lg text-dark-secondary hover:text-dark-primary hover:bg-dark-subtle transition-colors cursor-pointer disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close admin dashboard"
              className="min-h-[36px] min-w-[36px] flex items-center justify-center p-1.5 rounded-lg text-dark-secondary hover:text-dark-primary hover:bg-dark-subtle transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="p-6 space-y-5 max-h-[80vh] overflow-y-auto">
          {error && (
            <div
              role="alert"
              className="p-3.5 rounded-xl bg-rose-950/40 border border-rose-500/30 text-rose-300 text-xs flex items-center gap-2.5"
            >
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
          )}

          {loading && !stats ? (
            <div className="py-16 text-center">
              <Loader2 className="w-7 h-7 animate-spin text-indigo-400 mx-auto mb-3" />
              <p className="text-xs text-dark-secondary">Loading system metrics…</p>
            </div>
          ) : stats ? (
            <>
              {/* Primary Metric Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="p-4 rounded-xl bg-dark-card border border-dark-border space-y-1.5">
                  <div className="flex items-center justify-between text-xs text-dark-secondary">
                    <span>Registered Users</span>
                    <Users className="w-4 h-4 text-indigo-400" />
                  </div>
                  <p className="text-2xl font-extrabold text-dark-primary">
                    {stats.total_users ?? 0}
                  </p>
                  <p className="text-[11px] text-dark-muted">
                    {usersByRole.admin ?? 0} admin · {usersByRole.user ?? 0} standard
                  </p>
                </div>

                <div className="p-4 rounded-xl bg-dark-card border border-dark-border space-y-1.5">
                  <div className="flex items-center justify-between text-xs text-dark-secondary">
                    <span>Total Searches</span>
                    <Search className="w-4 h-4 text-sky-400" />
                  </div>
                  <p className="text-2xl font-extrabold text-dark-primary">
                    {stats.total_searches ?? 0}
                  </p>
                  <p className="text-[11px] text-dark-muted">
                    Persisted research sessions
                  </p>
                </div>

                <div className="p-4 rounded-xl bg-dark-card border border-dark-border space-y-1.5">
                  <div className="flex items-center justify-between text-xs text-dark-secondary">
                    <span>Saved Papers</span>
                    <Bookmark className="w-4 h-4 text-amber-400" />
                  </div>
                  <p className="text-2xl font-extrabold text-dark-primary">
                    {stats.total_saved_papers ?? 0}
                  </p>
                  <p className="text-[11px] text-dark-muted">
                    Bookmarked across users
                  </p>
                </div>
              </div>

              {/* Redis & Cache Telemetry */}
              <div className="p-5 rounded-xl bg-dark-card border border-dark-border space-y-4">
                <div className="flex items-center justify-between border-b border-dark-border-subtle pb-3">
                  <div className="flex items-center gap-2 text-sm font-semibold text-dark-primary">
                    <Database className="w-4 h-4 text-indigo-400" />
                    <span>Redis &amp; Cache Telemetry</span>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                      stats.redis_connected
                        ? "bg-emerald-950/40 text-emerald-300 border-emerald-500/30"
                        : "bg-amber-950/40 text-amber-300 border-amber-500/30"
                    }`}
                  >
                    <Activity className="w-3 h-3" />
                    {stats.redis_connected ? "Redis Connected" : "In-Memory Fallback"}
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  <div className="p-3 rounded-lg bg-dark-inset border border-dark-border-subtle">
                    <p className="text-dark-muted text-[11px]">Cache Hits</p>
                    <p className="text-base font-bold text-dark-primary mt-0.5">
                      {cacheMetrics.hits ?? redisInfo.keyspace_hits ?? 0}
                    </p>
                  </div>
                  <div className="p-3 rounded-lg bg-dark-inset border border-dark-border-subtle">
                    <p className="text-dark-muted text-[11px]">Cache Misses</p>
                    <p className="text-base font-bold text-dark-primary mt-0.5">
                      {cacheMetrics.misses ?? redisInfo.keyspace_misses ?? 0}
                    </p>
                  </div>
                  <div className="p-3 rounded-lg bg-dark-inset border border-dark-border-subtle">
                    <p className="text-dark-muted text-[11px]">Hit Rate</p>
                    <p className="text-base font-bold text-emerald-400 mt-0.5">
                      {cacheMetrics.hit_rate_percent ?? redisInfo.hit_rate_percent ?? 0}%
                    </p>
                  </div>
                  <div className="p-3 rounded-lg bg-dark-inset border border-dark-border-subtle">
                    <p className="text-dark-muted text-[11px]">
                      {stats.redis_connected ? "Memory Used" : "Cached Entries"}
                    </p>
                    <p className="text-base font-bold text-dark-primary mt-0.5">
                      {stats.redis_connected
                        ? redisInfo.used_memory_human || "N/A"
                        : cacheMetrics.cached_entries ?? 0}
                    </p>
                  </div>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
