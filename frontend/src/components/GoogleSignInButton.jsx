import React, { useState, useEffect, useCallback } from "react";
import { Loader2 } from "lucide-react";
import { useAuth } from "../context/AuthContext";

/**
 * Reusable "Continue with Google" button for Login and Register pages.
 * Supports Google Identity Services (ID token) with automatic fallback to
 * OAuth2 Authorization Code redirect (/auth/google/callback).
 */
export default function GoogleSignInButton({
  onSuccess,
  onError,
  disabled = false,
  label = "Continue with Google",
}) {
  const { loginWithGoogle, googleClientId, googleRedirectUri } = useAuth();
  const [busy, setBusy] = useState(false);

  const handleCredentialResponse = useCallback(
    async (response) => {
      if (!response?.credential) {
        onError?.("Google did not return a valid credential.");
        return;
      }
      setBusy(true);
      try {
        await loginWithGoogle({ id_token: response.credential });
        onSuccess?.();
      } catch (err) {
        const detail = err?.response?.data?.detail;
        onError?.(
          typeof detail === "string"
            ? detail
            : "Google sign-in failed. Please try again."
        );
      } finally {
        setBusy(false);
      }
    },
    [loginWithGoogle, onError, onSuccess]
  );

  // Initialize Google Identity Services when both script and clientId are available
  useEffect(() => {
    if (!googleClientId || !window.google?.accounts?.id) return;
    try {
      window.google.accounts.id.initialize({
        client_id: googleClientId,
        callback: handleCredentialResponse,
        auto_select: false,
      });
    } catch {
      // Non-fatal: redirect flow remains available
    }
  }, [googleClientId, handleCredentialResponse]);

  const startOAuthCodeRedirect = (clientId, redirectUri) => {
    const targetRedirect =
      redirectUri || `${window.location.origin}/auth/google/callback`;
    const params = new URLSearchParams({
      client_id: clientId,
      redirect_uri: targetRedirect,
      response_type: "code",
      scope: "openid email profile",
      access_type: "offline",
      prompt: "select_account",
    });
    window.location.assign(
      `https://accounts.google.com/o/oauth2/v2/auth?${params.toString()}`
    );
  };

  const handleClick = async () => {
    onError?.("");
    let activeClientId = googleClientId;
    let activeRedirectUri = googleRedirectUri;

    // Lazy config lookup if context didn't load client ID yet
    if (!activeClientId) {
      setBusy(true);
      try {
        const { fetchAuthConfig } = await import("../services/api");
        const res = await fetchAuthConfig();
        activeClientId = res?.data?.google_client_id || null;
        activeRedirectUri = res?.data?.google_redirect_uri || activeRedirectUri;
      } catch {
        // Handled below
      } finally {
        setBusy(false);
      }
    }

    if (!activeClientId) {
      onError?.(
        "Google Sign-In is not configured on this server. Set GOOGLE_CLIENT_ID in .env to enable it."
      );
      return;
    }

    if (window.google?.accounts?.id) {
      try {
        window.google.accounts.id.initialize({
          client_id: activeClientId,
          callback: handleCredentialResponse,
          auto_select: false,
        });
        window.google.accounts.id.prompt((notification) => {
          if (
            notification.isNotDisplayed?.() ||
            notification.isSkippedMoment?.()
          ) {
            // Fall back cleanly to full OAuth2 redirect when One Tap prompt is suppressed
            startOAuthCodeRedirect(activeClientId, activeRedirectUri);
          }
        });
        return;
      } catch {
        // Fall through to redirect flow
      }
    }

    startOAuthCodeRedirect(activeClientId, activeRedirectUri);
  };

  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={disabled || busy}
      className="w-full flex items-center justify-center gap-3 py-2.5 px-4 rounded-xl border border-dark-border bg-dark-inset text-dark-primary text-sm font-medium hover:bg-dark-card-hover disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
    >
      {busy ? (
        <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
      ) : (
        <svg className="w-5 h-5 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
          <path
            fill="#4285F4"
            d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
          />
          <path
            fill="#34A853"
            d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
          />
          <path
            fill="#FBBC05"
            d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
          />
          <path
            fill="#EA4335"
            d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
          />
        </svg>
      )}
      <span>{label}</span>
    </button>
  );
}
