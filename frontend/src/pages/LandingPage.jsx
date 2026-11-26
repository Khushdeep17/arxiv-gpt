import React from "react";
import { Link } from "react-router-dom";
import {
  BookOpen,
  Sparkles,
  ArrowRight,
  Search,
  FileText,
  Layers,
  FileDown,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";

const FEATURE_CARDS = [
  {
    title: "Ask in Plain English",
    description:
      "Search by question or topic without memorizing query syntax. Filter recent papers from 30 days up to 3 years in one click.",
    icon: Search,
    badgeClass: "bg-indigo-600/10 border-indigo-500/20 text-indigo-400",
  },
  {
    title: "Structured Paper Summaries",
    description:
      "Skip dense walls of text with scannable TL;DRs, key contributions, methods, core findings, and copy-ready citations.",
    icon: FileText,
    badgeClass: "bg-sky-600/10 border-sky-500/20 text-sky-400",
  },
  {
    title: "Cross-Paper Synthesis",
    description:
      "Compare multiple studies side by side to spot shared consensus, differing approaches, and open research gaps across the field.",
    icon: Layers,
    badgeClass: "bg-emerald-600/10 border-emerald-500/20 text-emerald-400",
  },
  {
    title: "PDF Briefs & Saved Library",
    description:
      "Bookmark important papers for your thesis or lab meetings, revisit past searches anytime, and download clean PDF study briefs.",
    icon: FileDown,
    badgeClass: "bg-amber-600/10 border-amber-500/20 text-amber-400",
  },
];

export default function LandingPage() {
  const { isAuthenticated } = useAuth();

  return (
    <div className="min-h-screen bg-dark-canvas text-dark-primary flex flex-col selection:bg-indigo-600/30">
      {/* ── Top Navigation Bar ────────────────────────────────────────── */}
      <header className="sticky top-0 z-30 bg-dark-sidebar/90 backdrop-blur-md border-b border-dark-border-subtle px-4 sm:px-8 py-3.5 shadow-sm">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-indigo-600 flex items-center justify-center text-white shadow-md shadow-indigo-950">
              <BookOpen className="w-5 h-5" />
            </div>
            <div className="flex flex-col">
              <span className="text-lg font-bold tracking-tight text-dark-primary leading-none">
                arXiv<span className="text-indigo-400">-GPT</span>
              </span>
              <span className="text-[11px] font-medium text-dark-muted tracking-wide mt-0.5">
                Research Literature Assistant
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3">
            {isAuthenticated ? (
              <Link
                to="/workspace"
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-sm shadow-indigo-950 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
              >
                <span>Open Workspace</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="px-4 py-2 rounded-xl text-xs font-semibold text-dark-secondary hover:text-dark-primary hover:bg-dark-card transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  className="px-4 py-2 rounded-xl text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 shadow-sm shadow-indigo-950 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
                >
                  Sign Up
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* ── Hero Section ─────────────────────────────────────────────── */}
      <main className="relative flex-1 flex flex-col items-center justify-center px-4 sm:px-6 pt-12 sm:pt-16 pb-16 text-center overflow-hidden">
        {/* Subtle Ambient Glow */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute top-0 left-1/2 -translate-x-1/2 w-[680px] h-[340px] bg-indigo-600/10 blur-3xl rounded-full"
        />

        <div className="relative max-w-4xl mx-auto space-y-5">
          {/* Audience Tag */}
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-indigo-950/70 border border-indigo-800/40 text-indigo-300 text-xs font-medium shadow-sm">
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            <span>Built for researchers, students &amp; academic teams</span>
          </div>

          {/* Main Headline */}
          <h1 className="text-4xl sm:text-6xl font-extrabold tracking-tight text-dark-primary leading-[1.12]">
            Stop skimming endless papers.{" "}
            <br className="hidden sm:block" />
            <span className="bg-gradient-to-r from-indigo-400 via-indigo-300 to-sky-400 bg-clip-text text-transparent">
              Grasp the key science in minutes.
            </span>
          </h1>

          {/* Subtitle */}
          <p className="text-base sm:text-lg text-dark-secondary max-w-2xl mx-auto leading-relaxed">
            Ask any research question or topic. arXiv-GPT finds relevant papers, highlights key methods and findings, compares consensus across studies, and exports a clean PDF reading brief.
          </p>

          {/* Core Action Buttons */}
          <div className="flex flex-col sm:flex-row items-center justify-center gap-3.5 pt-3">
            <Link
              to="/workspace"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2.5 px-7 py-3.5 rounded-2xl text-sm font-bold text-white bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 shadow-lg shadow-indigo-950/60 transition-all hover:scale-[1.02] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
            >
              <span>Start Researching</span>
              <ArrowRight className="w-4 h-4" />
            </Link>

            {!isAuthenticated && (
              <Link
                to="/login"
                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-2xl text-sm font-semibold text-dark-primary bg-dark-card hover:bg-dark-card-hover border border-dark-border transition-colors shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
              >
                <span>Sign In</span>
              </Link>
            )}
          </div>
          {!isAuthenticated && (
            <p className="text-xs text-dark-muted">
              Free instant search with no sign-up required &bull; Sign in to save history &amp; bookmarks
            </p>
          )}

          {/* 1-Click Try Example Pills */}
          <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
            <span className="text-xs text-dark-muted">Try a topic:</span>
            {[
              "Mixture of Experts in LLMs",
              "Retrieval-Augmented Generation",
              "Test-Time Compute & Reasoning",
            ].map((topic) => (
              <Link
                key={topic}
                to={`/workspace?q=${encodeURIComponent(topic)}`}
                className="text-xs font-medium px-3 py-1 rounded-full bg-dark-card hover:bg-dark-card-hover text-dark-secondary hover:text-indigo-300 border border-dark-border hover:border-indigo-500/40 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
              >
                {topic}
              </Link>
            ))}
          </div>
        </div>

        {/* ── Feature Highlights Grid ───────────────────────────────────── */}
        <section
          aria-labelledby="landing-features-heading"
          className="relative max-w-6xl mx-auto mt-14 sm:mt-16 w-full"
        >
          <h2
            id="landing-features-heading"
            className="text-xs font-semibold uppercase tracking-widest text-dark-muted mb-5 text-center"
          >
            Designed for faster literature reviews
          </h2>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5 text-left">
            {FEATURE_CARDS.map(({ title, description, icon: Icon, badgeClass }) => (
              <div
                key={title}
                className="p-6 rounded-2xl border border-dark-border bg-dark-card/70 hover:bg-dark-card transition-colors flex flex-col gap-3 shadow-sm"
              >
                <div className={`w-10 h-10 rounded-xl border flex items-center justify-center ${badgeClass}`}>
                  <Icon className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-dark-primary">
                  {title}
                </h3>
                <p className="text-sm text-dark-secondary leading-relaxed">
                  {description}
                </p>
              </div>
            ))}
          </div>
        </section>
      </main>

      {/* ── Footer ───────────────────────────────────────────────────── */}
      <footer className="border-t border-dark-border-subtle py-6 px-4 text-center text-xs text-dark-muted">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
          <p>© {new Date().getFullYear()} arXiv-GPT · Research Literature Assistant powered by arXiv.</p>
          <div className="flex items-center gap-4">
            <Link
              to="/workspace"
              className="hover:text-dark-secondary transition-colors rounded px-1 py-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
            >
              Workspace
            </Link>
            {isAuthenticated ? (
              <Link
                to="/settings"
                className="hover:text-dark-secondary transition-colors rounded px-1 py-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
              >
                Settings
              </Link>
            ) : (
              <Link
                to="/login"
                className="hover:text-dark-secondary transition-colors rounded px-1 py-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
              >
                Sign In
              </Link>
            )}
            <a
              href="https://arxiv.org"
              target="_blank"
              rel="noopener noreferrer"
              className="hover:text-dark-secondary transition-colors rounded px-1 py-0.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400"
            >
              arXiv.org
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
