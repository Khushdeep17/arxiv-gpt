import { useState, useCallback } from "react";
import { deepDivePaper, formatApiError } from "../services/api";

const ARXIV_ID_RE = /(?:abs|pdf)\/([0-9]{4}\.[0-9]{4,5}|[a-z-]+(?:\.[A-Z]{2})?\/[0-9]{7})/i;

export function extractCanonicalArxivId(url) {
  if (!url || typeof url !== "string") return "";
  const match = ARXIV_ID_RE.exec(url.trim());
  return match ? match[1].toLowerCase() : "";
}

/**
 * Matches two paper objects by canonical URL, paper_id, or arXiv identifier
 * so Workspace search results, History entries, and Saved Papers stay synced.
 */
export function isSamePaper(a, b) {
  if (!a || !b) return false;
  if (a.paper_id && b.paper_id && a.paper_id === b.paper_id) return true;

  const urlA = typeof a.url === "string" ? a.url.trim() : "";
  const urlB = typeof b.url === "string" ? b.url.trim() : "";
  if (urlA && urlB && urlA === urlB) return true;

  const idA = a.arxiv_id || extractCanonicalArxivId(urlA);
  const idB = b.arxiv_id || extractCanonicalArxivId(urlB);
  return Boolean(idA && idB && String(idA).toLowerCase() === String(idB).toLowerCase());
}

/**
 * Pure state transformers for Full PDF Deep Dive and two-way version switching.
 */
export function applyDeepDiveToPaper(paperRecord, updatedSummary, updatedSource = "full_pdf") {
  return {
    ...paperRecord,
    abstract_summary:
      paperRecord.abstract_summary ||
      (paperRecord.analysis_source !== "full_pdf" ? paperRecord.summary : null),
    full_summary: updatedSummary,
    summary: updatedSummary,
    analysis_source: updatedSource,
  };
}

export function applyVersionSwitchToPaper(paperRecord, targetSource) {
  const nextSummary =
    targetSource === "abstract" ? paperRecord.abstract_summary : paperRecord.full_summary;
  if (!nextSummary) return paperRecord;
  return {
    ...paperRecord,
    summary: nextSummary,
    analysis_source: targetSource,
  };
}

export function usePaperOperations({ handleRateLimitError, onError }) {
  const [deepDivingUrl, setDeepDivingUrl] = useState(null);

  const runDeepDive = useCallback(
    async (paper, onSuccess) => {
      const targetUrl = typeof paper?.url === "string" ? paper.url.trim() : "";
      if (!targetUrl || deepDivingUrl) return;
      setDeepDivingUrl(targetUrl);
      if (onError) onError("");
      try {
        const authorsList = (Array.isArray(paper.authors) ? paper.authors : [paper.authors])
          .map((a) => String(a || "").trim())
          .filter(Boolean);

        const res = await deepDivePaper({
          title: String(paper.title || "Untitled").trim().slice(0, 512),
          url: targetUrl,
          authors: authorsList,
          published: paper.published ? String(paper.published).trim() : null,
          category: paper.category ? String(paper.category).trim() : null,
          abstract:
            typeof paper.abstract === "string" && paper.abstract.trim()
              ? paper.abstract.trim()
              : null,
        });

        const updatedSummary = res.data?.summary;
        const updatedSource = res.data?.analysis_source || "full_pdf";
        if (updatedSummary && onSuccess) {
          onSuccess(updatedSummary, updatedSource);
        }
      } catch (err) {
        console.error("Deep dive analysis failed:", err);
        if (!handleRateLimitError?.(err) && onError) {
          onError(formatApiError(err, "Could not run deep dive analysis on this paper."));
        }
      } finally {
        setDeepDivingUrl(null);
      }
    },
    [deepDivingUrl, handleRateLimitError, onError]
  );

  return {
    deepDivingUrl,
    runDeepDive,
  };
}
