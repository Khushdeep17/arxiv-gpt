import axios from "axios";
import { buildSseHeaders, parseSseChunks } from "./sseUtils";

// ----------------------------------------------------------------
// Token storage helpers — single source of truth.
// ----------------------------------------------------------------
const TOKEN_KEY = "arxiv_gpt_token";

export const tokenStorage = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

// ----------------------------------------------------------------
// Axios instance — same-origin calls, dynamic Authorization header.
// ----------------------------------------------------------------
const API = axios.create({ baseURL: "/" });

// Request interceptor: attach Bearer token when one exists.
API.interceptors.request.use((config) => {
  const token = tokenStorage.get();
  if (token) {
    config.headers["Authorization"] = `Bearer ${token}`;
  }
  return config;
});

// Response interceptor: automatically clear token on 401 Unauthorized and notify AuthContext
API.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response && error.response.status === 401) {
      const url = error.config?.url || "";
      if (
        !url.includes("/auth/login") &&
        !url.includes("/auth/register") &&
        !url.includes("/auth/google") &&
        !url.includes("/auth/reset-password")
      ) {
        const hadToken = Boolean(tokenStorage.get());
        tokenStorage.clear();
        if (hadToken && typeof window !== "undefined") {
          window.dispatchEvent(new Event("auth:unauthorized"));
        }
      }
    }
    return Promise.reject(error);
  }
);

// ----------------------------------------------------------------
// Auth & Account Settings endpoints
// ----------------------------------------------------------------

export const registerUser = (email, password, fullName) =>
  API.post("/auth/register", {
    email,
    password,
    full_name: fullName || undefined,
  });

export const loginUser = (email, password) =>
  API.post("/auth/login", { email, password });

export const fetchCurrentUser = () =>
  API.get("/auth/me");

export const updateProfile = (data) =>
  API.patch("/auth/profile", data);

export const changePassword = (data) =>
  API.post("/auth/change-password", data);

export const setPassword = (data) =>
  API.post("/auth/set-password", data);

export const logoutUser = () =>
  API.post("/auth/logout");

export const deleteAccount = () =>
  API.delete("/auth/account");

export const fetchAuthConfig = () =>
  API.get("/auth/config");

// Google OAuth2 (accepts ID token string or { code, redirect_uri } payload)
export const googleAuth = (payload) =>
  API.post("/auth/google", typeof payload === "string" ? { id_token: payload } : payload);

// Forgot / Reset Password
export const forgotPassword = (email) =>
  API.post("/auth/forgot-password", { email });

export const resetPassword = (token, newPassword) =>
  API.post("/auth/reset-password", { token, new_password: newPassword });

// Admin stats (requires role='admin' token)
export const fetchAdminStats = () =>
  API.get("/api/v1/admin/stats");

// ----------------------------------------------------------------
// Research endpoints (Async Job Queue & SSE Streaming)
// ----------------------------------------------------------------

export const submitResearchJob = (data) =>
  API.post("/api/v1/research/jobs", data);

export const getJobStatus = (jobId) =>
  API.get(`/api/v1/research/jobs/${encodeURIComponent(jobId)}`);

export const subscribeToJobStream = (jobId, onProgress, onComplete, onError) => {
  // Direct connection in local dev (port 3000) prevents CRA proxy from buffering SSE chunks.
  // Match browser hostname (localhost vs 127.0.0.1) for clean CORS matching.
  const isLocalDev = typeof window !== "undefined" && window.location && window.location.port === "3000";
  const host = typeof window !== "undefined" && window.location?.hostname === "127.0.0.1" ? "127.0.0.1" : "localhost";
  const baseUrl = isLocalDev ? `http://${host}:8000` : "";
  const url = `${baseUrl}/api/v1/research/jobs/${encodeURIComponent(jobId)}/stream`;
  const token = tokenStorage.get();

  let eventSource = null;
  let fetchController = null;
  let isDone = false;
  let pollTimer = null;

  const stopAll = () => {
    isDone = true;
    if (pollTimer) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    if (fetchController) {
      fetchController.abort();
      fetchController = null;
    }
  };

  // Resilient polling fallback whenever SSE drops while the job is still running
  const startFallbackPolling = (startedAt = Date.now()) => {
    const MAX_POLL_DURATION_MS = 180000;
    const pollOnce = async () => {
      if (isDone) return;
      try {
        const statusRes = await getJobStatus(jobId);
        const job = statusRes?.data;
        if (!job) {
          throw new Error("Empty job status");
        }
        if (job.status === "COMPLETED") {
          stopAll();
          onComplete(job);
          return;
        }
        if (job.status === "FAILED") {
          stopAll();
          onError({ error: job.error || job.message || "Research job failed" });
          return;
        }
        // Still PENDING or RUNNING: update stepper live and keep polling
        onProgress({
          stage: job.stage || "RUNNING",
          progress: job.progress || 25,
          message: job.message || "Executing research pipeline...",
        });
        if (Date.now() - startedAt >= MAX_POLL_DURATION_MS) {
          stopAll();
          onError({ error: "Research job timed out. Check Search History in a moment." });
          return;
        }
        pollTimer = setTimeout(pollOnce, 1200);
      } catch {
        stopAll();
        onError({ error: "Connection interrupted" });
      }
    };
    pollOnce();
  };

  const handleSseEvent = (eventName, rawData) => {
    if (isDone) return true;
    if (eventName === "progress") {
      try {
        onProgress(JSON.parse(rawData));
      } catch (err) {
        console.error("SSE parse error:", err);
      }
      return false;
    }
    if (eventName === "complete") {
      try {
        const data = JSON.parse(rawData);
        stopAll();
        onComplete(data);
      } catch (err) {
        console.error("SSE parse error:", err);
        stopAll();
      }
      return true;
    }
    if (eventName === "error") {
      stopAll();
      try {
        onError(JSON.parse(rawData) || { error: "Research job failed" });
      } catch {
        onError({ error: "Research job failed" });
      }
      return true;
    }
    return false;
  };

  // Native EventSource cannot attach Authorization headers, so authenticated users
  // stream via fetch + ReadableStream to preserve Bearer auth without leaking tokens in URLs.
  if (token && typeof fetch === "function") {
    fetchController = typeof AbortController !== "undefined" ? new AbortController() : null;
    (async () => {
      try {
        const response = await fetch(url, {
          method: "GET",
          headers: buildSseHeaders(token),
          ...(fetchController ? { signal: fetchController.signal } : {}),
        });

        if (response.status === 401) {
          const hadToken = Boolean(tokenStorage.get());
          tokenStorage.clear();
          if (hadToken && typeof window !== "undefined") {
            window.dispatchEvent(new Event("auth:unauthorized"));
          }
          stopAll();
          onError({ error: "Session expired. Please sign in again." });
          return;
        }

        if (response.status === 403 || response.status === 404) {
          stopAll();
          onError({
            error:
              response.status === 403
                ? "Not authorized to access this research job."
                : "Research job not found.",
          });
          return;
        }

        if (!response.ok || !response.body?.getReader) {
          if (!isDone) startFallbackPolling();
          return;
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";

        while (!isDone) {
          const { value, done } = await reader.read();
          if (value) {
            buffer += decoder.decode(value, { stream: !done });
            const { events, remainder } = parseSseChunks(buffer);
            buffer = remainder;
            for (const evt of events) {
              if (handleSseEvent(evt.event, evt.data)) {
                return;
              }
            }
          }
          if (done) {
            if (buffer.trim()) {
              const { events } = parseSseChunks(`${buffer}\n\n`);
              for (const evt of events) {
                if (handleSseEvent(evt.event, evt.data)) {
                  return;
                }
              }
            }
            if (!isDone) {
              startFallbackPolling();
            }
            return;
          }
        }
      } catch (err) {
        if (isDone || err?.name === "AbortError") return;
        startFallbackPolling();
      }
    })();

    return stopAll;
  }

  eventSource = new EventSource(url);

  eventSource.addEventListener("progress", (e) => {
    handleSseEvent("progress", e.data);
  });

  eventSource.addEventListener("complete", (e) => {
    handleSseEvent("complete", e.data);
  });

  eventSource.addEventListener("error", (e) => {
    if (isDone) return;
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }

    // Server-emitted named `event: error` contains structured JSON payload
    if (e.data) {
      handleSseEvent("error", e.data);
      return;
    }

    // Native EventSource network/CORS interruption: fall back seamlessly to polling
    startFallbackPolling();
  });

  return stopAll;
};

export const searchPapers = (data) =>
  API.post("/search", data);

export const synthesizePapers = (data) =>
  API.post("/api/v1/research/synthesize", data);

export const generatePdfReport = (data) =>
  API.post("/api/v1/research/pdf", data);

export const deepDivePaper = (data) =>
  API.post("/api/v1/research/deep-dive", data);

export const fetchHistory = () =>
  API.get("/history");

export const updateHistoryItem = (searchId, data) =>
  API.patch(`/history/${encodeURIComponent(searchId)}`, data);

export const deleteHistoryItem = (searchId) =>
  API.delete(`/history/${encodeURIComponent(searchId)}`);

// ----------------------------------------------------------------
// Saved Papers & Bookmarks endpoints
// ----------------------------------------------------------------

export const fetchSavedPapers = () =>
  API.get("/saved-papers");

export const fetchSavedPaperUrls = () =>
  API.get("/saved-papers/urls");

export const toggleSavePaper = (paperData) =>
  API.post("/saved-papers/toggle", paperData);

export const removeSavedPaper = (identifier) =>
  API.delete(`/saved-papers/${encodeURIComponent(identifier)}`);

export const downloadPdfUrl = (filename) => {
  const isLocalDev = typeof window !== "undefined" && window.location && window.location.port === "3000";
  const baseUrl = isLocalDev ? "http://127.0.0.1:8000" : "";
  const safe = filename ? filename.replace(/\\/g, "/").split("/").pop() : "";
  return `${baseUrl}/download_pdf?filename=${encodeURIComponent(safe)}`;
};

export const downloadPdfBlob = async (filename, suggestedName) => {
  const url = downloadPdfUrl(filename);

  // Resolve target storage (S3 presigned URL vs local FileResponse) via same-API JSON
  // check to avoid cross-origin redirect Origin:null tainting in browser fetch().
  const resolveResponse = await fetch(`${url}&resolve=true`);
  if (!resolveResponse.ok) {
    throw new Error(`Failed to download PDF (${resolveResponse.status})`);
  }

  const contentType = resolveResponse.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    const meta = await resolveResponse.json();
    if (meta.storage === "s3" && meta.download_url) {
      const a = document.createElement("a");
      a.href = meta.download_url;
      a.rel = "noopener noreferrer";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      return;
    }
  }

  // Local disk fallback (direct response without cross-origin redirect)
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Failed to download PDF (${response.status})`);
  }
  const blob = await response.blob();
  const blobUrl = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = blobUrl;

  let cleanName = "";
  if (suggestedName && typeof suggestedName === "string") {
    cleanName = suggestedName.trim().replace(/[^a-zA-Z0-9_-]/g, "_");
  }
  if (!cleanName || cleanName === "research_report") {
    const rawBase = filename ? filename.replace(/\\/g, "/").split("/").pop() : "";
    cleanName = rawBase.replace(/\.pdf$/i, "") || "arxiv_gpt_report";
  }
  if (!cleanName.toLowerCase().endsWith(".pdf")) {
    cleanName += ".pdf";
  }

  a.download = cleanName;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(blobUrl);
};

// Re-export diagnostic error formatter
export { formatApiError } from "./errorHandler";
