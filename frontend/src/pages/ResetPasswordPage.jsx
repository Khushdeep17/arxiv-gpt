import React, { useState, useEffect, useRef } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { BookOpen, Eye, EyeOff, AlertCircle, CheckCircle, Loader2, ArrowRight } from "lucide-react";

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const token = searchParams.get("token") || "";
  const redirectTimerRef = useRef(null);

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  useEffect(() => {
    if (!token) {
      setError("No reset token found. Please use the link from your email.");
    }
  }, [token]);

  useEffect(() => {
    return () => {
      if (redirectTimerRef.current) {
        clearTimeout(redirectTimerRef.current);
      }
    };
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    if (!newPassword.trim()) {
      setError("Password cannot be blank or whitespace only.");
      return;
    }
    if (newPassword.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setPending(true);
    try {
      const { resetPassword, tokenStorage } = await import("../services/api");
      await resetPassword(token, newPassword);
      // Backend revokes active sessions on reset; clear stale local token before navigating
      tokenStorage.clear();
      window.dispatchEvent(new Event("auth:unauthorized"));
      setSuccess(true);
      redirectTimerRef.current = setTimeout(() => navigate("/login"), 3000);
    } catch (err) {
      const detail = err?.response?.data?.detail;
      setError(
        typeof detail === "string"
          ? detail
          : "Failed to reset password. The link may have expired."
      );
    } finally {
      setPending(false);
    }
  };

  return (
    <div className="min-h-screen bg-dark-canvas flex flex-col justify-center py-12 sm:px-6 lg:px-8 selection:bg-indigo-600/30">
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <Link
          to="/"
          className="inline-flex items-center gap-2.5 text-dark-primary group focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded-xl p-1"
        >
          <div className="w-10 h-10 rounded-xl bg-indigo-600 flex items-center justify-center text-white shadow-md">
            <BookOpen className="w-5 h-5" />
          </div>
          <span className="text-2xl font-bold tracking-tight text-dark-primary">
            arXiv<span className="text-indigo-400">-GPT</span>
          </span>
        </Link>
        <h1 className="mt-6 text-2xl font-extrabold text-dark-primary">Set new password</h1>
        <p className="mt-2 text-sm text-dark-secondary">
          Enter a new password for your account.
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md px-4 sm:px-0">
        <div className="bg-dark-card py-8 px-6 sm:px-10 rounded-2xl border border-dark-border shadow-2xl">
          {error && (
            <div role="alert" className="mb-6 p-4 rounded-xl bg-rose-950/30 border border-rose-900/50 text-rose-300 text-sm flex items-start gap-3">
              <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {success ? (
            <div className="p-4 rounded-xl bg-emerald-950/30 border border-emerald-900/50 text-emerald-300 text-sm flex items-start gap-3">
              <CheckCircle className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Password reset successfully!</p>
                <p className="mt-1 text-xs text-emerald-400">Redirecting you to sign in…</p>
                <Link
                  to="/login"
                  className="inline-flex items-center gap-1 mt-2.5 text-xs font-semibold text-indigo-300 hover:text-indigo-200 hover:underline"
                >
                  Sign in now <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-5" noValidate>
              <div>
                <label htmlFor="new-password" className="block text-sm font-medium text-dark-secondary mb-1.5">
                  New Password
                </label>
                <div className="relative">
                  <input
                    id="new-password"
                    type={showPassword ? "text" : "password"}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="At least 8 characters"
                    autoComplete="new-password"
                    required
                    disabled={pending || !token}
                    className="w-full px-4 py-2.5 pr-11 rounded-xl border border-dark-border bg-dark-inset text-dark-primary text-sm placeholder:text-dark-muted focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-50 transition-colors"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute inset-y-0 right-0 px-3.5 flex items-center text-dark-muted hover:text-dark-secondary focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded-r-xl"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div>
                <label htmlFor="confirm-password" className="block text-sm font-medium text-dark-secondary mb-1.5">
                  Confirm New Password
                </label>
                <input
                  id="confirm-password"
                  type={showPassword ? "text" : "password"}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Repeat your new password"
                  autoComplete="new-password"
                  required
                  disabled={pending || !token}
                  className="w-full px-4 py-2.5 rounded-xl border border-dark-border bg-dark-inset text-dark-primary text-sm placeholder:text-dark-muted focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-50 transition-colors"
                />
              </div>

              <button
                type="submit"
                disabled={pending || !token}
                className="w-full flex items-center justify-center gap-2 py-3 px-4 rounded-xl font-semibold text-white bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed transition-colors text-sm"
              >
                {pending ? (
                  <><Loader2 className="w-4 h-4 animate-spin" /><span>Resetting…</span></>
                ) : (
                  <><span>Reset password</span><ArrowRight className="w-4 h-4" /></>
                )}
              </button>
            </form>
          )}

          <div className="mt-6 text-center text-sm">
            <Link to="/login" className="text-indigo-400 hover:text-indigo-300 hover:underline font-medium">
              ← Back to sign in
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
