import React from "react";
import {
  Sparkles,
  Loader2,
  CheckCircle2,
  FileText,
  FileDown,
  Clock,
  AlertCircle,
  X,
} from "lucide-react";

/**
 * Shared cooldown alert banner displayed when upstream AI rate limits trigger.
 */
export function RateLimitBanner({ isRateLimited, secondsLeft }) {
  if (!isRateLimited) return null;

  return (
    <div
      role="alert"
      className="flex items-center justify-between rounded-2xl border border-amber-500/30 bg-amber-500/10 px-5 py-3.5 text-sm text-amber-200 shadow-md animate-fadeIn"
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
  );
}

/**
 * Shared dismissible alert banner for request and compilation errors.
 */
export function ErrorAlertBanner({ error, onDismiss }) {
  if (!error) return null;

  return (
    <div
      role="alert"
      className="p-4 rounded-xl bg-rose-950/30 border border-rose-900/50 text-rose-300 text-sm flex items-start justify-between gap-3 shadow-sm"
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
        <div>
          <h4 className="font-semibold text-rose-200">Action Required</h4>
          <p className="mt-0.5 text-xs text-rose-300/90">{error}</p>
        </div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss message"
          className="p-1 rounded-lg text-rose-300/70 hover:text-rose-100 hover:bg-rose-900/40 transition-colors shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400"
        >
          <X className="w-4 h-4" />
        </button>
      )}
    </div>
  );
}

/**
 * Shared toolbar for Meta-Synthesis and PDF Report compilation/download
 * across WorkspacePage and SavedPapersPage.
 */
export default function ResearchActionsBar({
  title = "Research Actions",
  badgeText,
  synthesis,
  synthesisLoading = false,
  onSynthesize,
  pdfFilename,
  pdfLoading = false,
  pdfDownloading = false,
  onCompilePdf,
  onDownloadPdf,
  isRateLimited = false,
}) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-2xl border border-dark-border bg-dark-card shadow-lg animate-fadeIn">
      <div className="flex items-center gap-2.5">
        <div className="w-8 h-8 rounded-xl bg-indigo-950/60 border border-indigo-800/40 flex items-center justify-center text-indigo-400 shrink-0">
          <Sparkles className="w-4 h-4" />
        </div>
        <div>
          <h3 className="text-xs font-semibold text-dark-primary flex items-center gap-2">
            <span>{title}</span>
            {badgeText && (
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-300 border border-indigo-500/20">
                {badgeText}
              </span>
            )}
          </h3>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        {!synthesis ? (
          <button
            type="button"
            onClick={onSynthesize}
            disabled={synthesisLoading || isRateLimited}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 text-white font-medium text-xs shadow-sm shadow-indigo-950 transition-all disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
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

        {!pdfFilename ? (
          <button
            type="button"
            onClick={onCompilePdf}
            disabled={pdfLoading || isRateLimited}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-dark-inset hover:bg-dark-subtle active:bg-dark-canvas border border-dark-border text-dark-primary font-medium text-xs transition-all disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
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
            disabled={pdfDownloading}
            onClick={onDownloadPdf}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 active:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed text-white font-medium text-xs shadow-sm shadow-emerald-950 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400"
          >
            <FileDown className="w-3.5 h-3.5" />
            <span>{pdfDownloading ? "Downloading..." : "Download Summary PDF"}</span>
          </button>
        )}
      </div>
    </div>
  );
}
