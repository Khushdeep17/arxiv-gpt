import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { BookOpen, AlertCircle, Loader2 } from "lucide-react";
import { useAuth } from "../context/AuthContext";

/**
 * Handles the OAuth2 Authorization Code redirect from Google (/auth/google/callback).
 */
export default function GoogleCallbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { loginWithGoogle, googleRedirectUri } = useAuth();
  const [error, setError] = useState("");
  const processedCodeRef = useRef(null);
  const isMountedRef = useRef(true);

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const oauthError = searchParams.get("error");
    if (oauthError) {
      setError(`Google sign-in cancelled or failed (${oauthError}).`);
      return;
    }

    const code = searchParams.get("code");
    if (!code) {
      setError("Missing Google authorization code. Please try signing in again.");
      return;
    }

    // Google authorization codes are single-use; guard against StrictMode double-effects
    if (processedCodeRef.current === code) {
      return;
    }
    processedCodeRef.current = code;

    const redirectUri =
      googleRedirectUri || `${window.location.origin}/auth/google/callback`;

    loginWithGoogle({ code, redirect_uri: redirectUri })
      .then(() => {
        if (isMountedRef.current) navigate("/workspace", { replace: true });
      })
      .catch((err) => {
        if (!isMountedRef.current) return;
        const detail = err?.response?.data?.detail;
        setError(
          typeof detail === "string"
            ? detail
            : "Google authentication failed. Please try again."
        );
      });
  }, [searchParams, loginWithGoogle, googleRedirectUri, navigate]);

  return (
    <div className="min-h-screen bg-dark-canvas flex flex-col justify-center items-center px-4">
      <div className="w-full max-w-md bg-dark-card border border-dark-border rounded-2xl p-8 text-center shadow-2xl space-y-5">
        <div className="w-11 h-11 rounded-xl bg-indigo-600 flex items-center justify-center text-white mx-auto shadow-md">
          <BookOpen className="w-5 h-5" />
        </div>

        {error ? (
          <>
            <div
              role="alert"
              className="p-4 rounded-xl bg-rose-950/30 border border-rose-900/50 text-rose-300 text-sm flex items-start gap-3 text-left"
            >
              <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
            <Link
              to="/login"
              className="inline-block text-sm font-semibold text-indigo-400 hover:text-indigo-300 hover:underline"
            >
              ← Return to sign in
            </Link>
          </>
        ) : (
          <div className="space-y-3 py-2">
            <Loader2 className="w-7 h-7 animate-spin text-indigo-400 mx-auto" />
            <p className="text-sm font-medium text-dark-primary">
              Completing Google sign-in…
            </p>
            <p className="text-xs text-dark-secondary">
              Verifying credentials and preparing your workspace.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
