import React, { useState, useRef } from "react";
import {
  Search,
  SlidersHorizontal,
  Loader2,
  Clock,
  Sparkles,
  Calendar,
  X,
} from "lucide-react";

const TIME_FILTERS = [
  { value: "all", label: "All Time", title: "Search across all publication dates" },
  { value: "30d", label: "30d", title: "Papers submitted in the past 30 days" },
  { value: "6m", label: "6m", title: "Papers submitted in the past 6 months" },
  { value: "1y", label: "1y", title: "Papers submitted in the past 1 year" },
  { value: "3y", label: "3y", title: "Papers submitted in the past 3 years" },
];

const RESEARCH_TOPIC_POOL = [
  "Vision Transformers in Computer Vision",
  "Self-Driving Vehicles and Sensor Fusion",
  "Parameter-Efficient Fine-Tuning with LoRA",
  "Retrieval-Augmented Generation (RAG) Architectures",
  "Mixture of Experts (MoE) in Large Language Models",
  "Diffusion Models for Generative Image Synthesis",
  "Graph Neural Networks for Recommendation Systems",
  "Reinforcement Learning from Human Feedback (RLHF)",
  "Neural Radiance Fields and 3D Gaussian Splatting",
  "State Space Models and Mamba Architectures",
  "Distributed Training and Pipeline Parallelism",
  "Zero-Knowledge Proofs in Decentralized Systems",
  "Autonomous Robot Navigation and SLAM",
  "Quantum Algorithms for Optimization Problems",
  "Test-Time Compute and Reasoning in LLMs",
  "Mechanistic Interpretability in Deep Networks",
];

export default function SearchBar({
  query,
  setQuery,
  onSearch,
  loading,
  disabled = false,
  disabledText = "",
}) {
  const [maxResults, setMaxResults] = useState(3);
  const [dateRange, setDateRange] = useState("all");
  const [validationError, setValidationError] = useState("");
  const inputRef = useRef(null);

  // Pick 4 random distinct topics on mount
  const [randomSuggestions] = useState(() => {
    const shuffled = [...RESEARCH_TOPIC_POOL].sort(() => 0.5 - Math.random());
    return shuffled.slice(0, 4);
  });

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!query || query.trim().length < 3) {
      setValidationError("Search query must be at least 3 characters long.");
      inputRef.current?.focus();
      return;
    }
    setValidationError("");
    onSearch({
      query: query.trim(),
      maxResults,
      sortBy: "relevance",
      dateRange,
    });
  };

  // Hard rule: Clicking suggestion only populates search input — never auto-submits
  const handleSuggestionClick = (topic) => {
    setQuery(topic);
    setValidationError("");
    inputRef.current?.focus();
  };

  return (
    <div className="bg-dark-card rounded-2xl border border-dark-border shadow-xl p-6 sm:p-7">
      <form onSubmit={handleSubmit} className="space-y-5" noValidate>
        {/* Main Search Input */}
        <div>
          <label
            htmlFor="search-input"
            className="block text-sm font-semibold text-dark-primary mb-2"
          >
            Research Topic or Question
          </label>
          <div className="relative">
            <div className="absolute inset-y-0 left-0 pl-4 flex items-center pointer-events-none text-dark-muted">
              <Search className="w-5 h-5" />
            </div>
            <input
              ref={inputRef}
              id="search-input"
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                if (validationError && e.target.value.trim().length >= 3) {
                  setValidationError("");
                }
              }}
              disabled={loading}
              placeholder="e.g. attention mechanism in vision transformers, multi-agent reinforcement learning"
              className="w-full pl-11 pr-10 py-3.5 rounded-xl border border-dark-border bg-dark-inset text-dark-primary text-base
                         placeholder:text-dark-muted focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/20
                         disabled:opacity-50 shadow-inner transition-colors"
            />
            {query && !loading && (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  setValidationError("");
                  inputRef.current?.focus();
                }}
                aria-label="Clear search query"
                title="Clear search"
                className="absolute inset-y-0 right-2 flex items-center justify-center my-auto w-7 h-7 rounded-lg text-dark-muted hover:text-dark-primary hover:bg-dark-subtle transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
          {validationError && (
            <p className="mt-1.5 text-xs text-rose-400 font-medium">
              {validationError}
            </p>
          )}
        </div>

        {/* Suggestion Chips */}
        <div className="flex flex-wrap items-center gap-2 pt-0.5">
          <span className="text-xs font-medium text-dark-muted flex items-center gap-1">
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            Suggestions:
          </span>
          {randomSuggestions.map((topic) => (
            <button
              key={topic}
              type="button"
              disabled={loading}
              onClick={() => handleSuggestionClick(topic)}
              title="Click to insert topic into search"
              className="text-xs font-medium px-2.5 py-1 rounded-full bg-dark-subtle text-dark-secondary
                         hover:bg-indigo-950/70 hover:text-indigo-300 hover:border-indigo-800/60 border border-dark-border transition-colors disabled:opacity-50 cursor-pointer"
            >
              {topic}
            </button>
          ))}
        </div>

        {/* Options & Controls */}
        <div className="pt-3 border-t border-dark-border-subtle flex flex-wrap items-center justify-between gap-3">
          {/* Max results slider */}
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 text-xs font-medium text-dark-secondary">
              <SlidersHorizontal className="w-3.5 h-3.5 text-dark-muted" />
              <span>Max Papers:</span>
            </div>
            <input
              type="range"
              min="1"
              max="10"
              value={maxResults}
              onChange={(e) => setMaxResults(parseInt(e.target.value, 10))}
              disabled={loading}
              className="w-20 sm:w-28 h-1.5 bg-dark-inset rounded-lg appearance-none cursor-pointer accent-indigo-500 disabled:opacity-50 border border-dark-border-subtle"
              aria-label="Max results"
            />
            <span className="text-xs font-bold px-2 py-0.5 rounded-md bg-dark-subtle text-dark-primary border border-dark-border min-w-[24px] text-center">
              {maxResults}
            </span>
          </div>

          {/* Single Time Window Filter (Segmented Pills) */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 text-xs font-medium text-dark-secondary">
              <Calendar className="w-3.5 h-3.5 text-dark-muted" />
              <span>Time:</span>
            </div>
            <div
              role="group"
              aria-label="Date range filter"
              className="inline-flex flex-wrap items-center gap-0.5 p-1 rounded-xl bg-dark-inset border border-dark-border"
            >
              {TIME_FILTERS.map((opt) => {
                const active = dateRange === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    disabled={loading}
                    title={opt.title}
                    aria-pressed={active}
                    onClick={() => setDateRange(opt.value)}
                    className={`whitespace-nowrap px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 ${
                      active
                        ? "bg-indigo-600 text-white shadow-sm"
                        : "text-dark-secondary hover:text-dark-primary hover:bg-dark-subtle"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Primary CTA */}
        <button
          type="submit"
          disabled={loading || disabled}
          className="w-full flex items-center justify-center gap-2 py-3 px-6 rounded-xl font-semibold text-white
                     bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 disabled:bg-indigo-950/80 disabled:text-indigo-400/60
                     disabled:cursor-not-allowed shadow-md shadow-indigo-950/50 transition-colors text-base"
        >
          {loading ? (
            <>
              <Loader2 className="w-5 h-5 animate-spin" />
              <span>Synthesizing Literature from arXiv…</span>
            </>
          ) : disabled ? (
            <>
              <Clock className="w-5 h-5 text-amber-400 animate-pulse" />
              <span>{disabledText || "Rate Limit Cooldown Active"}</span>
            </>
          ) : (
            <>
              <Search className="w-5 h-5" />
              <span>Search & Summarize Papers</span>
            </>
          )}
        </button>
      </form>
    </div>
  );
}
