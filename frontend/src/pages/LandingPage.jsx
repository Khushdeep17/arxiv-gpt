import React from "react";
import { Link } from "react-router-dom";
import {
  BookOpen,
  Sparkles,
  ArrowRight,
  Zap,
  Cpu,
  FileText,
  DownloadCloud,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";

export default function LandingPage() {
  const { isAuthenticated } = useAuth();

  return (
    <div className="min-h-screen bg-dark-canvas text-dark-primary flex flex-col selection:bg-indigo-600/30">
      {/* ── Top Navigation Bar ────────────────────────────────────────── */}
      <header className="sticky top-0 z-30 bg-dark-sidebar/90 backdrop-blur-md border-b border-dark-border-subtle px-4 sm:px-8 py-3.5 shadow-xs">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-indigo-600 flex items-center justify-center text-white shadow-md shadow-indigo-950">
              <BookOpen className="w-5 h-5" />
            </div>
            <div className="flex flex-col">
              <span className="text-lg font-bold tracking-tight text-dark-primary leading-none">
                arXiv<span className="text-indigo-400">-GPT</span>
              </span>
              <span className="text-[10px] font-medium text-dark-muted tracking-wide mt-0.5">
                Autonomous Research Intelligence
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {isAuthenticated ? (
              <Link
                to="/workspace"
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-sm shadow-indigo-950 transition-colors"
              >
                <span>Open Workspace</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="px-3.5 py-1.5 rounded-xl text-xs font-semibold text-dark-secondary hover:text-dark-primary hover:bg-dark-card transition-colors"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  className="px-3.5 py-1.5 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-sm shadow-indigo-950 transition-colors"
                >
                  Sign Up
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* ── Hero Section ─────────────────────────────────────────────── */}
      <main className="flex-1 flex flex-col items-center justify-center px-4 sm:px-6 pt-16 pb-20 text-center">
        <div className="max-w-4xl mx-auto space-y-6">
          {/* Subtle Tag */}
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-indigo-950/70 border border-indigo-800/40 text-indigo-300 text-xs font-medium shadow-xs">
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            <span>Autonomous Scientific Literature Intelligence</span>
          </div>

          {/* Main Headline */}
          <h1 className="text-4xl sm:text-6xl font-extrabold tracking-tight text-dark-primary leading-tight">
            Stop skimming papers. <br />
            <span className="bg-gradient-to-r from-indigo-400 via-indigo-300 to-sky-400 bg-clip-text text-transparent">
              Synthesize scientific literature in seconds.
            </span>
          </h1>

          {/* Subtitle */}
          <p className="text-base sm:text-lg text-dark-secondary max-w-2xl mx-auto leading-relaxed">
            arXiv-GPT autonomously decomposes your research topics, queries preprint literature with high concurrency, and extracts structured key contributions and TL;DR summaries in seconds.
          </p>

          {/* Core Action Buttons */}
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3.5 pt-4">
            <Link
              to="/workspace"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2.5 px-7 py-3.5 rounded-2xl text-sm font-bold text-white bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 shadow-lg shadow-indigo-950/60 transition-all hover:scale-[1.02]"
            >
              <span>Guest Mode</span>
              <ArrowRight className="w-4 h-4" />
            </Link>

            {!isAuthenticated && (
              <Link
                to="/login"
                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-2xl text-sm font-semibold text-dark-primary bg-dark-card hover:bg-dark-card-hover border border-dark-border transition-colors shadow-xs"
              >
                <span>Sign In</span>
              </Link>
            )}
          </div>
        </div>

        {/* ── Feature Highlights Grid (4 clean SDE / Engineering Pillars) ── */}
        <section className="max-w-6xl mx-auto mt-20 w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5 text-left">
          {/* Card 1 */}
          <div className="p-6 rounded-2xl border border-dark-border bg-dark-card/60 backdrop-blur-xs flex flex-col space-y-3 shadow-xs">
            <div className="w-10 h-10 rounded-xl bg-indigo-600/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400">
              <Zap className="w-5 h-5" />
            </div>
            <h3 className="text-sm font-bold text-dark-primary">
              High Concurrency & Async I/O
            </h3>
            <p className="text-xs text-dark-secondary leading-relaxed">
              Parallelized LLM execution with bounded async semaphores. Fetches and processes multiple research papers concurrently in under 5 seconds.
            </p>
          </div>

          {/* Card 2 */}
          <div className="p-6 rounded-2xl border border-dark-border bg-dark-card/60 backdrop-blur-xs flex flex-col space-y-3 shadow-xs">
            <div className="w-10 h-10 rounded-xl bg-sky-600/10 border border-sky-500/20 flex items-center justify-center text-sky-400">
              <Cpu className="w-5 h-5" />
            </div>
            <h3 className="text-sm font-bold text-dark-primary">
              Taxonomy Query Planner
            </h3>
            <p className="text-xs text-dark-secondary leading-relaxed">
              Autonomously decomposes natural language queries into exact arXiv subject categories (cs.AI, cs.CL, stat.ML) and boolean operators.
            </p>
          </div>

          {/* Card 3 */}
          <div className="p-6 rounded-2xl border border-dark-border bg-dark-card/60 backdrop-blur-xs flex flex-col space-y-3 shadow-xs">
            <div className="w-10 h-10 rounded-xl bg-emerald-600/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
              <FileText className="w-5 h-5" />
            </div>
            <h3 className="text-sm font-bold text-dark-primary">
              Structured Extraction
            </h3>
            <p className="text-xs text-dark-secondary leading-relaxed">
              Extracts high-fidelity TL;DR summaries, key methodological contributions, and citation metadata formatted for rapid consumption.
            </p>
          </div>

          {/* Card 4 */}
          <div className="p-6 rounded-2xl border border-dark-border bg-dark-card/60 backdrop-blur-xs flex flex-col space-y-3 shadow-xs">
            <div className="w-10 h-10 rounded-xl bg-amber-600/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
              <DownloadCloud className="w-5 h-5" />
            </div>
            <h3 className="text-sm font-bold text-dark-primary">
              Executive PDF Dossiers
            </h3>
            <p className="text-xs text-dark-secondary leading-relaxed">
              Automated compilation of complete research briefings into clean, publication-ready PDF documents with instant download.
            </p>
          </div>
        </section>
      </main>

      {/* ── Footer ───────────────────────────────────────────────────── */}
      <footer className="border-t border-dark-border-subtle py-6 px-4 text-center text-xs text-dark-muted">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
          <p>© {new Date().getFullYear()} arXiv-GPT. Autonomous Scientific Research Engine.</p>
          <div className="flex items-center gap-4">
            <Link to="/workspace" className="hover:text-dark-secondary transition-colors">
              Workspace
            </Link>
            <Link to="/login" className="hover:text-dark-secondary transition-colors">
              Sign In
            </Link>
            <a
              href="https://arxiv.org"
              target="_blank"
              rel="noreferrer"
              className="hover:text-dark-secondary transition-colors"
            >
              arXiv.org
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
