import React, { useState } from "react";
import { Link, useNavigate, Navigate } from "react-router-dom";
import { BookOpen, Eye, EyeOff, AlertCircle, ArrowRight, Loader2 } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import GoogleSignInButton from "../components/GoogleSignInButton";

export default function LoginPage() {
  const { login, isAuthenticated, loading: authLoading } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  // Forgot-password sub-state
  const [showForgotForm, setShowForgotForm] = useState(false);
  const [forgotEmail, setForgotEmail] = useState("");
  const [forgotPending, setForgotPending] = useState(false);
  const [forgotSuccess, setForgotSuccess] = useState("");

  // If already authenticated and not loading, redirect to research workspace
  if (!authLoading && isAuthenticated) {
    return <Navigate to="/workspace" replace />;
  }

  const validate = () => {
    if (!email.trim()) return "Email address is required.";
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()))
      return "Please enter a valid email address.";
    if (!password) return "Password is required.";
    return null;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    const validationError = validate();
    if (validationError) {
      setError(validationError);
      return;
    }

    setPending(true);
    try {
      await login(email.trim(), password);
      navigate("/workspace");
    } catch (err) {
      const status = err?.response?.status;
      const detail = err?.response?.data?.detail;

      if (status === 401) {
        setError("Invalid email or password. Please check your credentials.");
      } else if (status === 400 && detail) {
        setError(typeof detail === "string" ? detail : "Invalid request.");
      } else if (status === 422 && detail) {
        if (Array.isArray(detail)) {
          setError(detail[0]?.msg || "Invalid input.");
        } else {
          setError(typeof detail === "string" ? detail : "Invalid input.");
        }
      } else {
        setError("Unable to connect to authentication service. Please try again.");
      }
    } finally {
      setPending(false);
    }
  };

  const handleForgotPassword = async (e) => {
    e.preventDefault();
    setForgotSuccess("");
    setError("");

    if (!forgotEmail.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(forgotEmail.trim())) {
      setError("Please enter a valid email address.");
      return;
    }

    setForgotPending(true);
    try {
      const { forgotPassword } = await import("../services/api");
      await forgotPassword(forgotEmail.trim().toLowerCase());
      setForgotSuccess(
        "If that email is registered, a password-reset link has been sent. Check your inbox."
      );
    } catch {
      // Always show neutral success message to prevent email enumeration
      setForgotSuccess(
        "If that email is registered, a password-reset link has been sent. Check your inbox."
      );
    } finally {
      setForgotPending(false);
    }
  };

  if (showForgotForm) {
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
          <h1 className="mt-6 text-2xl font-extrabold text-dark-primary">Reset your password</h1>
          <p className="mt-2 text-sm text-dark-secondary">
            Enter your email and we&apos;ll send a reset link.
          </p>
        </div>

        <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md px-4 sm:px-0">
          <div className="bg-dark-card py-8 px-6 sm:px-10 rounded-2xl border border-dark-border shadow-2xl">
            {error && (
              <div
                role="alert"
                className="mb-6 p-4 rounded-xl bg-rose-950/30 border border-rose-900/50 text-rose-300 text-sm flex items-start gap-3"
              >
                <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}
            {forgotSuccess ? (
              <div
                role="status"
                className="p-4 rounded-xl bg-emerald-950/30 border border-emerald-900/50 text-emerald-300 text-sm space-y-3"
              >
                <p>{forgotSuccess}</p>
                <button
                  type="button"
                  onClick={() => {
                    setForgotSuccess("");
                    setError("");
                  }}
                  className="text-xs text-indigo-300 hover:text-indigo-200 hover:underline font-medium cursor-pointer"
                >
                  Try another email
                </button>
              </div>
            ) : (
              <form onSubmit={handleForgotPassword} className="space-y-5" noValidate>
                <div>
                  <label
                    htmlFor="forgot-email"
                    className="block text-sm font-medium text-dark-secondary mb-1.5"
                  >
                    Email address
                  </label>
                  <input
                    id="forgot-email"
                    type="email"
                    value={forgotEmail}
                    onChange={(e) => setForgotEmail(e.target.value)}
                    placeholder="you@example.com"
                    autoComplete="email"
                    required
                    disabled={forgotPending}
                    className="w-full px-4 py-2.5 rounded-xl border border-dark-border bg-dark-inset text-dark-primary text-sm placeholder:text-dark-muted focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20 disabled:opacity-50 transition-colors"
                  />
                </div>
                <button
                  type="submit"
                  disabled={forgotPending}
                  className="w-full flex items-center justify-center gap-2 py-3 px-4 rounded-xl font-semibold text-white bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed transition-colors text-sm cursor-pointer"
                >
                  {forgotPending ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      <span>Sending…</span>
                    </>
                  ) : (
                    <>
                      <span>Send reset link</span>
                      <ArrowRight className="w-4 h-4" />
                    </>
                  )}
                </button>
              </form>
            )}

            <div className="mt-6 text-center text-sm">
              <button
                type="button"
                onClick={() => {
                  setShowForgotForm(false);
                  setForgotEmail("");
                  setError("");
                  setForgotSuccess("");
                }}
                className="text-indigo-400 hover:text-indigo-300 hover:underline font-medium cursor-pointer"
              >
                ← Back to sign in
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-dark-canvas flex flex-col justify-center py-12 sm:px-6 lg:px-8 selection:bg-indigo-600/30">
      {/* Brand Header */}
      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
        <Link
          to="/"
          className="inline-flex items-center gap-2.5 text-dark-primary group focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded-xl p-1"
        >
          <div className="w-10 h-10 rounded-xl bg-indigo-600 flex items-center justify-center text-white shadow-md shadow-indigo-950 group-hover:bg-indigo-500 transition-colors">
            <BookOpen className="w-5 h-5" />
          </div>
          <span className="text-2xl font-bold tracking-tight text-dark-primary">
            arXiv<span className="text-indigo-400">-GPT</span>
          </span>
        </Link>
        <h1 className="mt-6 text-2xl sm:text-3xl font-extrabold text-dark-primary tracking-tight">
          Welcome back
        </h1>
        <p className="mt-2 text-sm text-dark-secondary">
          Sign in to access your persistent research history and saved queries.
        </p>
      </div>

      {/* Card Form */}
      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md px-4 sm:px-0">
        <div className="bg-dark-card py-8 px-6 sm:px-10 rounded-2xl border border-dark-border shadow-2xl">
          {error && (
            <div
              role="alert"
              className="mb-6 p-4 rounded-xl bg-rose-950/30 border border-rose-900/50 text-rose-300 text-sm flex items-start gap-3"
            >
              <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {/* Google Sign-In */}
          <div className="mb-5">
            <GoogleSignInButton
              onSuccess={() => navigate("/workspace")}
              onError={setError}
              disabled={pending}
            />
          </div>

          <div className="relative mb-5">
            <div className="absolute inset-0 flex items-center">
              <div className="w-full border-t border-dark-border-subtle" />
            </div>
            <div className="relative flex justify-center text-xs text-dark-muted">
              <span className="bg-dark-card px-3">or sign in with email</span>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-5" noValidate>
            <div>
              <label
                htmlFor="email"
                className="block text-sm font-medium text-dark-secondary mb-1.5"
              >
                Email address
              </label>
              <input
                id="email"
                type="email"
                name="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                autoComplete="email"
                required
                disabled={pending}
                className="w-full px-4 py-2.5 rounded-xl border border-dark-border bg-dark-inset text-dark-primary text-sm
                           placeholder:text-dark-muted focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20
                           disabled:opacity-50 transition-colors"
              />
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label
                  htmlFor="password"
                  className="block text-sm font-medium text-dark-secondary"
                >
                  Password
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setShowForgotForm(true);
                    setForgotEmail((prev) => prev || email.trim());
                    setError("");
                  }}
                  className="text-xs text-indigo-400 hover:text-indigo-300 hover:underline font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded cursor-pointer"
                >
                  Forgot password?
                </button>
              </div>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  name="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  required
                  disabled={pending}
                  className="w-full px-4 py-2.5 pr-11 rounded-xl border border-dark-border bg-dark-inset text-dark-primary text-sm
                             placeholder:text-dark-muted focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20
                             disabled:opacity-50 transition-colors"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute inset-y-0 right-0 px-3.5 flex items-center text-dark-muted hover:text-dark-secondary focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 rounded-r-xl"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={pending}
              className="w-full mt-2 flex items-center justify-center gap-2 py-3 px-4 rounded-xl font-semibold text-white
                         bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 disabled:opacity-50
                         disabled:cursor-not-allowed shadow-md shadow-indigo-950/50 transition-colors text-sm cursor-pointer"
            >
              {pending ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Signing in…</span>
                </>
              ) : (
                <>
                  <span>Sign in</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          <div className="mt-6 pt-6 border-t border-dark-border-subtle text-center text-sm text-dark-secondary">
            Don&apos;t have an account?{" "}
            <Link
              to="/register"
              className="font-medium text-indigo-400 hover:text-indigo-300 hover:underline"
            >
              Create an account
            </Link>
          </div>
        </div>

        <p className="mt-8 text-center text-xs text-dark-muted">
          <Link to="/" className="text-dark-muted hover:text-dark-secondary transition-colors">
            ← Continue as guest in Research Assistant
          </Link>
        </p>
      </div>
    </div>
  );
}
