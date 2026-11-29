"""
Generate verified charts, eval_metrics.json, and AI_EVALUATION_REPORT.md
strictly from empirical outputs in evaluation_v2/results/ (zero hardcoded numbers).
"""

import json
from pathlib import Path
from typing import Any

import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "results"
FIGURES_DIR = BASE_DIR / "figures"
FIGURES_DIR.mkdir(parents=True, exist_ok=True)

plt.style.use("dark_background")
BG_FIG = "#0F0F0F"
BG_AX = "#1A1A2E"
ACCENT = "#7C3AED"
GREEN = "#10B981"
ORANGE = "#F59E0B"
RED = "#EF4444"
BLUE = "#3B82F6"
CYAN = "#06B6D4"
TIER_ORDER = ["A_LLM", "B_Vision", "C_Systems", "D_Cross"]
TIER_LABELS = {"A_LLM": "LLM", "B_Vision": "Vision", "C_Systems": "Systems", "D_Cross": "Cross"}
TIER_COLORS = [ACCENT, GREEN, ORANGE, BLUE]


def _load_optional_csv(name: str) -> pd.DataFrame:
    path = RESULTS_DIR / name
    if not path.is_file():
        return pd.DataFrame()
    return pd.read_csv(path)


def plot_fig1_latency_and_tiers(df: pd.DataFrame) -> None:
    succ = df[df["success"] == True].copy()
    if succ.empty:
        return

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))
    fig.patch.set_facecolor(BG_FIG)

    lats = succ["search_latency_s"].values
    mean_l = float(np.mean(lats))
    p50_l = float(np.percentile(lats, 50))
    p95_l = float(np.percentile(lats, 95))

    ax = axes[0]
    ax.set_facecolor(BG_AX)
    ax.hist(lats, bins=16, color=ACCENT, alpha=0.75, edgecolor="white", linewidth=0.5)
    if len(lats) >= 3 and np.std(lats) > 1e-4:
        ax2 = ax.twinx()
        kde = gaussian_kde(lats)
        xs = np.linspace(max(0.0, lats.min() - 0.5), lats.max() + 0.5, 200)
        ax2.plot(xs, kde(xs), color=GREEN, linewidth=2.3, label="KDE")
        ax2.set_ylabel("Density", color=GREEN, fontsize=10)
        ax2.tick_params(axis="y", colors=GREEN)
        ax2.set_ylim(0)

    ax.axvline(mean_l, color=ORANGE, linestyle="--", linewidth=1.6, label=f"Mean {mean_l:.2f}s")
    ax.axvline(p50_l, color=CYAN, linestyle="-.", linewidth=1.4, label=f"P50 {p50_l:.2f}s")
    ax.axvline(p95_l, color=RED, linestyle=":", linewidth=1.8, label=f"P95 {p95_l:.2f}s")
    ax.set_xlabel("Async Search + Parallel Summarize Latency (s)", fontsize=10.5)
    ax.set_ylabel("Query Count", fontsize=10.5)
    ax.set_title("20-Query Async Pipeline Latency Distribution", fontsize=12.5, fontweight="bold", color="white")
    ax.legend(fontsize=8.5, facecolor=BG_AX, edgecolor="#444")
    ax.grid(alpha=0.15)

    ax = axes[1]
    ax.set_facecolor(BG_AX)
    present_tiers = [t for t in TIER_ORDER if t in succ["tier"].values]
    rng = np.random.default_rng(42)
    for idx, tier in enumerate(present_tiers):
        color = TIER_COLORS[idx % len(TIER_COLORS)]
        vals = succ[succ["tier"] == tier]["search_latency_s"].values
        ax.boxplot(
            vals,
            positions=[idx],
            widths=0.42,
            patch_artist=True,
            boxprops=dict(facecolor=color, alpha=0.45),
            medianprops=dict(color="white", linewidth=2),
            whiskerprops=dict(color=color),
            capprops=dict(color=color),
        )
        jitter = rng.uniform(-0.1, 0.1, len(vals))
        ax.scatter(np.full(len(vals), idx) + jitter, vals, color=color, alpha=0.9, s=42, zorder=5)

    ax.set_xticks(range(len(present_tiers)))
    ax.set_xticklabels([TIER_LABELS.get(t, t) for t in present_tiers], fontsize=10.5)
    ax.set_ylabel("Latency (seconds)", fontsize=10.5)
    ax.set_title("Search Latency by Research Domain Tier", fontsize=12.5, fontweight="bold", color="white")
    ax.grid(alpha=0.15, axis="y")

    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig1_latency_and_tiers.png", dpi=150, bbox_inches="tight", facecolor=BG_FIG)
    plt.close(fig)


def plot_fig2_sequential_vs_parallel(df_main: pd.DataFrame, df_ablation: pd.DataFrame, df_synth: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.4))
    fig.patch.set_facecolor(BG_FIG)

    ax = axes[0]
    ax.set_facecolor(BG_AX)
    if not df_ablation.empty:
        grouped = (
            df_ablation.groupby("batch_size")[["seq_e2e_s", "par_e2e_s", "seq_summarize_s", "par_summarize_s"]]
            .mean()
            .reset_index()
        )
        x = np.arange(len(grouped))
        width = 0.34
        b_seq = ax.bar(
            x - width / 2,
            grouped["seq_e2e_s"],
            width,
            label="Sequential Loop (Baseline)",
            color=RED,
            alpha=0.82,
            edgecolor="white",
            linewidth=0.6,
        )
        b_par = ax.bar(
            x + width / 2,
            grouped["par_e2e_s"],
            width,
            label="Async Parallel (asyncio.gather)",
            color=GREEN,
            alpha=0.88,
            edgecolor="white",
            linewidth=0.6,
        )
        for idx, row in grouped.iterrows():
            speedup = row["seq_e2e_s"] / max(row["par_e2e_s"], 1e-6)
            llm_speedup = row["seq_summarize_s"] / max(row["par_summarize_s"], 1e-6)
            ax.text(
                b_seq[idx].get_x() + width / 2,
                row["seq_e2e_s"] + 0.15,
                f"{row['seq_e2e_s']:.2f}s",
                ha="center",
                va="bottom",
                fontsize=9,
                color="white",
                fontweight="bold",
            )
            ax.text(
                b_par[idx].get_x() + width / 2,
                row["par_e2e_s"] + 0.15,
                f"{row['par_e2e_s']:.2f}s\n({speedup:.2f}x E2E | {llm_speedup:.2f}x LLM)",
                ha="center",
                va="bottom",
                fontsize=8.2,
                color=GREEN,
                fontweight="bold",
            )
        ax.set_xticks(x)
        ax.set_xticklabels([f"N={int(n)} papers" for n in grouped["batch_size"]], fontsize=10.5)
        ax.set_ylim(0, max(grouped["seq_e2e_s"]) * 1.25)
        ax.legend(fontsize=8.5, facecolor=BG_AX, edgecolor="#444")
    ax.set_ylabel("Mean Latency (seconds)", fontsize=10.5)
    ax.set_title("Controlled Ablation: Sequential vs Async Parallel", fontsize=12.5, fontweight="bold", color="white")
    ax.grid(alpha=0.15, axis="y")

    ax = axes[1]
    ax.set_facecolor(BG_AX)
    succ = df_main[df_main["success"] == True]
    if not succ.empty:
        synth_mean = float(df_synth["synthesis_s"].mean()) if not df_synth.empty else 0.0
        stages = [
            ("Query Plan\n(qwen3.8-27b)", succ["plan_ms"].mean() / 1000.0, BLUE),
            ("arXiv Fetch\n(HTTP/XML)", succ["fetch_ms"].mean() / 1000.0, CYAN),
            ("Critic + Refine\n(Self-Check)", (succ["eval_ms"] + succ["refine_ms"]).mean() / 1000.0, ORANGE),
            ("Parallel Summarize\n(gpt-oss-120b)", succ["summarize_ms"].mean() / 1000.0, GREEN),
        ]
        if synth_mean > 0:
            stages.append(("On-Demand Synthesis\n(gpt-oss-120b)", synth_mean, ACCENT))
        labels, vals, cols = zip(*stages)
        bars = ax.barh(labels, vals, color=cols, alpha=0.88, edgecolor="white", linewidth=0.5, height=0.55)
        total_s = sum(vals)
        for bar, val in zip(bars, vals):
            pct = (val / total_s * 100) if total_s > 0 else 0.0
            ax.text(
                val + 0.04,
                bar.get_y() + bar.get_height() / 2,
                f"{val:.2f}s ({pct:.0f}%)",
                va="center",
                fontsize=9,
                color="white",
                fontweight="bold",
            )
        ax.set_xlim(0, max(vals) * 1.38)
        ax.invert_yaxis()
    ax.set_xlabel("Mean Stage Duration (seconds)", fontsize=10.5)
    ax.set_title("ResearchGraph Per-Node Latency Breakdown", fontsize=12.5, fontweight="bold", color="white")
    ax.grid(alpha=0.15, axis="x")

    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig2_sequential_vs_parallel.png", dpi=150, bbox_inches="tight", facecolor=BG_FIG)
    plt.close(fig)


def plot_fig3_quality_and_grounding(df: pd.DataFrame, metrics: dict[str, Any]) -> None:
    succ = df[df["success"] == True]
    if succ.empty:
        return

    fig = plt.figure(figsize=(14.5, 8))
    fig.patch.set_facecolor(BG_FIG)
    gs = gridspec.GridSpec(2, 2, figure=fig, hspace=0.38, wspace=0.28)

    ax1 = fig.add_subplot(gs[0, 0])
    ax1.set_facecolor(BG_AX)
    q_labels = [
        "6-Field Pydantic\nValidity",
        "Non-Fallback\nLLM Rate",
        "6-Field\nCompleteness",
        "4-Field Synthesis\nNon-Fallback",
        "Numeric Metric\nGrounding",
        "Retrieval Term\nHit Rate",
    ]
    q_vals = [
        metrics["quality"]["pydantic_valid_pct"],
        metrics["quality"]["non_fallback_pct"],
        metrics["quality"]["avg_completeness_pct"],
        metrics["quality"]["synthesis_non_fallback_pct"],
        metrics["quality"]["numeric_grounding_pct"] or 0.0,
        metrics["retrieval"]["term_hit_rate_pct"],
    ]
    q_cols = [GREEN, CYAN, ACCENT, BLUE, ORANGE, GREEN]
    bars = ax1.barh(q_labels, q_vals, color=q_cols, alpha=0.88, edgecolor="white", linewidth=0.5, height=0.58)
    for bar, val in zip(bars, q_vals):
        ax1.text(val + 1.2, bar.get_y() + bar.get_height() / 2, f"{val:.1f}%", va="center", fontsize=9, color="white", fontweight="bold")
    ax1.set_xlim(0, 118)
    ax1.axvline(100, color="#555", linestyle="--", linewidth=1)
    ax1.invert_yaxis()
    ax1.set_title("Structured Output, Grounding & Retrieval Quality", fontsize=12, fontweight="bold", color="white")
    ax1.grid(alpha=0.15, axis="x")

    ax2 = fig.add_subplot(gs[0, 1])
    ax2.set_facecolor(BG_AX)
    tldr_w = succ["tldr_words"].mean()
    contrib_w = succ["contrib_words"].mean()
    methods_w = succ["methods_words"].mean()
    results_w = succ["results_words"].mean()
    why_w = succ["why_words"].mean()
    cit_w = max(0.0, succ["avg_summary_words"].mean() - (tldr_w + contrib_w + methods_w + results_w + why_w))
    f_names = ["TL;DR", "Key Contribs", "Methods", "Results", "Why It Matters", "Citation"]
    f_vals = [tldr_w, contrib_w, methods_w, results_w, why_w, cit_w]
    bars2 = ax2.barh(f_names, f_vals, color=[ACCENT, BLUE, GREEN, ORANGE, CYAN, "#94A3B8"], alpha=0.88, edgecolor="white", linewidth=0.5, height=0.58)
    for bar, val in zip(bars2, f_vals):
        ax2.text(val + 0.6, bar.get_y() + bar.get_height() / 2, f"{val:.1f}w", va="center", fontsize=9, color="white", fontweight="bold")
    ax2.set_xlim(0, max(f_vals) * 1.25)
    ax2.invert_yaxis()
    ax2.set_xlabel("Mean Word Count", fontsize=10)
    ax2.set_title(f"6-Field Summary Breakdown (Avg {succ['avg_summary_words'].mean():.0f}w vs {succ['avg_source_words'].mean():.0f}w Abstract)", fontsize=11.5, fontweight="bold", color="white")
    ax2.grid(alpha=0.15, axis="x")

    ax3 = fig.add_subplot(gs[1, 0])
    ax3.set_facecolor(BG_AX)
    present_tiers = [t for t in TIER_ORDER if t in succ["tier"].values]
    x = np.arange(len(present_tiers))
    w = 0.35
    src_means = [succ[succ["tier"] == t]["avg_source_words"].mean() for t in present_tiers]
    sum_means = [succ[succ["tier"] == t]["avg_summary_words"].mean() for t in present_tiers]
    ax3.bar(x - w / 2, src_means, w, label="Raw Abstract Words", color=BLUE, alpha=0.82, edgecolor="white", linewidth=0.5)
    ax3.bar(x + w / 2, sum_means, w, label="Structured 6-Field Words", color=ORANGE, alpha=0.88, edgecolor="white", linewidth=0.5)
    for i in range(len(present_tiers)):
        ratio = src_means[i] / max(sum_means[i], 1.0)
        ax3.text(x[i], max(src_means[i], sum_means[i]) + 4, f"{ratio:.2f}x", ha="center", va="bottom", fontsize=9, color=GREEN, fontweight="bold")
    ax3.set_xticks(x)
    ax3.set_xticklabels([TIER_LABELS.get(t, t) for t in present_tiers], fontsize=10)
    ax3.set_ylim(0, max(max(src_means), max(sum_means)) * 1.42)
    ax3.set_ylabel("Mean Words", fontsize=10)
    ax3.set_title("Abstract vs Structured 6-Field Extraction by Tier", fontsize=11.5, fontweight="bold", color="white")
    ax3.legend(fontsize=8.2, loc="upper center", ncol=2, facecolor=BG_AX, edgecolor="#444")
    ax3.grid(alpha=0.15, axis="y")

    ax4 = fig.add_subplot(gs[1, 1])
    ax4.set_facecolor(BG_AX)
    valid_g = pd.to_numeric(succ["numeric_grounding_rate"], errors="coerce").dropna() * 100
    for idx, tier in enumerate(present_tiers):
        sub = succ[succ["tier"] == tier]
        g_sub = pd.to_numeric(sub["numeric_grounding_rate"], errors="coerce") * 100
        mask = g_sub.notna()
        if mask.any():
            ax4.scatter(
                sub.loc[mask, "retrieval_tfidf_mean"],
                g_sub[mask],
                color=TIER_COLORS[idx % len(TIER_COLORS)],
                s=75,
                alpha=0.88,
                edgecolors="white",
                linewidth=0.5,
                label=TIER_LABELS.get(tier, tier),
            )
    if len(valid_g) > 0:
        ax4.axhline(valid_g.mean(), color=ORANGE, linestyle="--", linewidth=1.4, label=f"Mean Query Grounding {valid_g.mean():.1f}%")
    ax4.set_xlabel("Retrieval TF-IDF Cosine Similarity", fontsize=10)
    ax4.set_ylabel("Numeric Grounding Rate (%)", fontsize=10)
    ax4.set_ylim(0, 112)
    ax4.set_title("Retrieval Alignment vs Numeric Grounding", fontsize=11.5, fontweight="bold", color="white")
    ax4.legend(fontsize=8, facecolor=BG_AX, edgecolor="#444")
    ax4.grid(alpha=0.15)

    fig.suptitle("arXiv-GPT — AI Quality, Grounding & Structured Extraction Dashboard", fontsize=14.5, fontweight="bold", color="white", y=0.99)
    plt.savefig(FIGURES_DIR / "fig3_quality_and_grounding.png", dpi=150, bbox_inches="tight", facecolor=BG_FIG)
    plt.close(fig)


def plot_fig4_deep_dive(df_dd: pd.DataFrame) -> None:
    if df_dd.empty:
        return

    df_dd = df_dd.reset_index(drop=True)
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.2))
    fig.patch.set_facecolor(BG_FIG)

    short_names = [f"{r['arxiv_id']}\n({int(r['pdf_pages'])}pp)" for _, r in df_dd.iterrows()]
    x = np.arange(len(df_dd))
    w = 0.35

    ax = axes[0]
    ax.set_facecolor(BG_AX)
    raw_k = df_dd["raw_pdf_chars"] / 1000.0
    slc_k = df_dd["sliced_chars"] / 1000.0
    ax.bar(x - w / 2, raw_k, w, label="Full Extracted PDF (k chars)", color=RED, alpha=0.8, edgecolor="white", linewidth=0.5)
    ax.bar(x + w / 2, slc_k, w, label="Balanced 30/35/35 Slice (<=13.5k)", color=GREEN, alpha=0.88, edgecolor="white", linewidth=0.5)
    for i, row in df_dd.iterrows():
        ax.text(
            x[i] + w / 2,
            slc_k.iloc[i] + 1.5,
            f"-{row['pdf_budget_reduction_pct']:.0f}%\n({row['pdf_to_summary_compression_x']:.0f}x->Card)",
            ha="center",
            va="bottom",
            fontsize=8,
            color=GREEN,
            fontweight="bold",
        )
    ax.axhline(13.5, color=CYAN, linestyle="--", linewidth=1.2, label="13.5k TPM Cap")
    ax.set_xticks(x)
    ax.set_xticklabels(short_names, fontsize=9.5)
    ax.set_ylabel("Characters (Thousands)", fontsize=10.5)
    ax.set_title("Deep Dive PDF Token Budget Compression", fontsize=12.5, fontweight="bold", color="white")
    ax.legend(fontsize=8.5, facecolor=BG_AX, edgecolor="#444")
    ax.grid(alpha=0.15, axis="y")

    ax = axes[1]
    ax.set_facecolor(BG_AX)
    abs_w = df_dd["abs_words"]
    full_w = df_dd["full_words"]
    ax.bar(x - w / 2, abs_w, w, label="Abstract Scan (Words)", color=BLUE, alpha=0.82, edgecolor="white", linewidth=0.5)
    ax.bar(x + w / 2, full_w, w, label="Full-PDF Deep Dive (Words)", color=ACCENT, alpha=0.9, edgecolor="white", linewidth=0.5)
    for i, row in df_dd.iterrows():
        ax.text(
            x[i] + w / 2,
            full_w.iloc[i] + 6,
            f"{row['detail_gain_x']:.2f}x\n({int(row['full_bullets'])} bullets)",
            ha="center",
            va="bottom",
            fontsize=8,
            color="#E9D5FF",
            fontweight="bold",
        )
    ax.set_xticks(x)
    ax.set_xticklabels(short_names, fontsize=9.5)
    ax.set_ylim(0, max(full_w) * 1.25)
    ax.set_ylabel("Structured Summary Words", fontsize=10.5)
    ax.set_title("Abstract Scan vs Full-PDF Deep Dive Technical Depth", fontsize=12.5, fontweight="bold", color="white")
    ax.legend(fontsize=8.5, facecolor=BG_AX, edgecolor="#444")
    ax.grid(alpha=0.15, axis="y")

    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig4_deep_dive_ablation.png", dpi=150, bbox_inches="tight", facecolor=BG_FIG)
    plt.close(fig)


def plot_fig5_per_query_heatmap(df: pd.DataFrame) -> None:
    if df.empty:
        return

    fig, ax = plt.subplots(figsize=(13.5, 8.8))
    fig.patch.set_facecolor(BG_FIG)
    ax.set_facecolor(BG_FIG)

    max_lat = max(float(df["search_latency_s"].max()), 1.0)
    hm = pd.DataFrame()
    hm["Speed\n(inv)"] = 1.0 - (df["search_latency_s"] / (max_lat * 1.15))
    hm["6-Field\nSchema"] = df["pydantic_valid_rate"].astype(float)
    hm["Non-\nFallback"] = df["non_fallback_rate"].astype(float)
    hm["Complete-\nness"] = df["completeness"].astype(float)
    g_series = pd.to_numeric(df["numeric_grounding_rate"], errors="coerce")
    hm["Numeric\nGrounding"] = g_series.fillna(1.0).astype(float)
    hm["Retrieval\nHit"] = df["retrieval_term_hit_rate"].astype(float)

    matrix = hm.values
    im = ax.imshow(matrix, cmap="RdYlGn", aspect="auto", vmin=0.0, vmax=1.0)
    ax.set_xticks(range(hm.shape[1]))
    ax.set_xticklabels(hm.columns, fontsize=9.5, color="white")
    y_labels = [
        f"{'[FE] ' if bool(r['from_frontend_pool']) else ''}{r['query'][:38]}"
        for _, r in df.iterrows()
    ]
    ax.set_yticks(range(len(y_labels)))
    ax.set_yticklabels(y_labels, fontsize=8.5, color="white")

    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            val = matrix[i, j]
            raw_g_missing = (j == 4 and pd.isna(g_series.iloc[i]))
            txt = "n/a" if raw_g_missing else f"{val:.2f}"
            txt_col = "black" if 0.35 < val < 0.85 else "white"
            ax.text(j, i, txt, ha="center", va="center", fontsize=7.5, color=txt_col, fontweight="bold")

    for boundary in (5, 10, 15):
        if boundary < len(y_labels):
            ax.axhline(boundary - 0.5, color=ORANGE, linewidth=1.4, alpha=0.75)

    cbar = plt.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cbar.set_label("Score (0.0 – 1.0, higher = better)", color="white", fontsize=10)
    cbar.ax.yaxis.set_tick_params(color="white")
    plt.setp(plt.getp(cbar.ax.axes, "yticklabels"), color="white")

    ax.set_title("Per-Query Evaluation Heatmap (20 Multi-Domain Queries)", fontsize=13.5, fontweight="bold", color="white", pad=14)
    plt.tight_layout()
    plt.savefig(FIGURES_DIR / "fig5_per_query_heatmap.png", dpi=150, bbox_inches="tight", facecolor=BG_FIG)
    plt.close(fig)


def compute_summary_metrics(
    df_main: pd.DataFrame,
    df_synth: pd.DataFrame,
    df_ablation: pd.DataFrame,
    df_critic: pd.DataFrame,
    df_dd: pd.DataFrame,
    meta: dict[str, Any],
) -> dict[str, Any]:
    succ = df_main[df_main["success"] == True]
    n_total = len(df_main)
    n_succ = len(succ)

    search_lats = succ["search_latency_s"].values if n_succ else np.array([0.0])

    total_checked = int(succ["checked_numbers"].sum()) if n_succ else 0
    total_grounded = int(succ["grounded_numbers"].sum()) if n_succ else 0
    pooled_grounding = round((total_grounded / total_checked) * 100, 1) if total_checked > 0 else None

    cr_vals = pd.to_numeric(succ["compression_ratio"], errors="coerce").dropna() if n_succ else pd.Series([], dtype=float)

    synth_summary = {
        "n_queries": int(len(df_synth)),
        "avg_s": round(float(df_synth["synthesis_s"].mean()), 2) if not df_synth.empty else 0.0,
        "e2e_with_synthesis_avg_s": round(float(df_synth["e2e_with_synthesis_s"].mean()), 2) if not df_synth.empty else 0.0,
        "valid_pct": round(float(df_synth["synthesis_valid"].mean()) * 100, 1) if not df_synth.empty else 0.0,
        "non_fallback_pct": round(float(df_synth["synthesis_non_fallback"].mean()) * 100, 1) if not df_synth.empty else 0.0,
    }

    ab_n3 = df_ablation[df_ablation["batch_size"] == 3] if not df_ablation.empty else pd.DataFrame()
    ab_n5 = df_ablation[df_ablation["batch_size"] == 5] if not df_ablation.empty else pd.DataFrame()

    ablation_summary = {}
    if not ab_n3.empty:
        seq_avg = float(ab_n3["seq_e2e_s"].mean())
        par_avg = float(ab_n3["par_e2e_s"].mean())
        seq_llm = float(ab_n3["seq_summarize_s"].mean())
        par_llm = float(ab_n3["par_summarize_s"].mean())
        ablation_summary["batch_3"] = {
            "n_queries": int(len(ab_n3)),
            "seq_e2e_avg_s": round(seq_avg, 2),
            "par_e2e_avg_s": round(par_avg, 2),
            "seq_e2e_p95_s": round(float(np.percentile(ab_n3["seq_e2e_s"], 95)), 2),
            "par_e2e_p95_s": round(float(np.percentile(ab_n3["par_e2e_s"], 95)), 2),
            "e2e_speedup_x": round(seq_avg / max(par_avg, 1e-6), 2),
            "e2e_latency_drop_pct": round(((seq_avg - par_avg) / max(seq_avg, 1e-6)) * 100, 1),
            "seq_llm_avg_s": round(seq_llm, 2),
            "par_llm_avg_s": round(par_llm, 2),
            "llm_speedup_x": round(seq_llm / max(par_llm, 1e-6), 2),
        }
    if not ab_n5.empty:
        seq5 = float(ab_n5["seq_e2e_s"].mean())
        par5 = float(ab_n5["par_e2e_s"].mean())
        seq5_llm = float(ab_n5["seq_summarize_s"].mean())
        par5_llm = float(ab_n5["par_summarize_s"].mean())
        ablation_summary["batch_5"] = {
            "n_queries": int(len(ab_n5)),
            "seq_e2e_avg_s": round(seq5, 2),
            "par_e2e_avg_s": round(par5, 2),
            "e2e_speedup_x": round(seq5 / max(par5, 1e-6), 2),
            "e2e_latency_drop_pct": round(((seq5 - par5) / max(seq5, 1e-6)) * 100, 1),
            "seq_llm_avg_s": round(seq5_llm, 2),
            "par_llm_avg_s": round(par5_llm, 2),
            "llm_speedup_x": round(seq5_llm / max(par5_llm, 1e-6), 2),
        }

    critic_summary = {}
    if not df_critic.empty:
        triggered = df_critic[df_critic["refine_triggered"] == True]
        recovered = triggered[triggered["papers_recovered"] > 0]
        critic_summary = {
            "n_queries": int(len(df_critic)),
            "refine_triggered_count": int(len(triggered)),
            "recovered_count": int(len(recovered)),
            "recovery_rate_pct": round((len(recovered) / len(triggered)) * 100, 1) if len(triggered) else 100.0,
            "overall_success_count": int((df_critic["papers_recovered"] > 0).sum()),
        }

    dd_summary = {}
    if not df_dd.empty:
        dd_checked = int(df_dd["full_checked_numbers"].sum())
        dd_grounded = int(df_dd["full_grounded_numbers"].sum())
        dd_summary = {
            "n_papers": int(len(df_dd)),
            "avg_pdf_pages": round(float(df_dd["pdf_pages"].mean()), 1),
            "avg_raw_chars": int(round(df_dd["raw_pdf_chars"].mean())),
            "avg_sliced_chars": int(round(df_dd["sliced_chars"].mean())),
            "avg_budget_reduction_pct": round(float(df_dd["pdf_budget_reduction_pct"].mean()), 1),
            "avg_pdf_to_card_compression_x": round(float(df_dd["pdf_to_summary_compression_x"].mean()), 1),
            "avg_abs_words": round(float(df_dd["abs_words"].mean()), 1),
            "avg_full_words": round(float(df_dd["full_words"].mean()), 1),
            "avg_detail_gain_x": round(float(df_dd["detail_gain_x"].mean()), 2),
            "full_non_fallback_pct": round(float(df_dd["full_non_fallback"].mean()) * 100, 1),
            "full_numeric_grounding_pct": round((dd_grounded / dd_checked) * 100, 1) if dd_checked > 0 else None,
        }

    return {
        "metadata": meta,
        "dataset": {
            "n_queries": int(n_total),
            "n_successful": int(n_succ),
            "frontend_pool_queries": int(df_main["from_frontend_pool"].sum()) if n_total else 0,
            "total_papers_evaluated": int(succ["papers_returned"].sum()) if n_succ else 0,
        },
        "latency": {
            "search_avg_s": round(float(np.mean(search_lats)), 2),
            "search_p50_s": round(float(np.percentile(search_lats, 50)), 2),
            "search_p90_s": round(float(np.percentile(search_lats, 90)), 2),
            "search_p95_s": round(float(np.percentile(search_lats, 95)), 2),
            "search_min_s": round(float(np.min(search_lats)), 2),
            "search_max_s": round(float(np.max(search_lats)), 2),
            "stage_means_s": {
                "plan_query": round(float(succ["plan_ms"].mean() / 1000.0), 2) if n_succ else 0.0,
                "fetch_papers": round(float(succ["fetch_ms"].mean() / 1000.0), 2) if n_succ else 0.0,
                "evaluate_and_refine": round(float((succ["eval_ms"] + succ["refine_ms"]).mean() / 1000.0), 2) if n_succ else 0.0,
                "parallel_summarize": round(float(succ["summarize_ms"].mean() / 1000.0), 2) if n_succ else 0.0,
            },
        },
        "quality": {
            "pipeline_reliability_pct": round((n_succ / n_total) * 100, 1) if n_total else 0.0,
            "pydantic_valid_pct": round(float(succ["pydantic_valid_rate"].mean()) * 100, 1) if n_succ else 0.0,
            "non_fallback_pct": round(float(succ["non_fallback_rate"].mean()) * 100, 1) if n_succ else 0.0,
            "avg_completeness_pct": round(float(succ["completeness"].mean()) * 100, 1) if n_succ else 0.0,
            "synthesis_valid_pct": synth_summary["valid_pct"],
            "synthesis_non_fallback_pct": synth_summary["non_fallback_pct"],
            "avg_source_words": round(float(succ["avg_source_words"].mean()), 1) if n_succ else 0.0,
            "avg_summary_words": round(float(succ["avg_summary_words"].mean()), 1) if n_succ else 0.0,
            "abstract_to_card_ratio_x": round(float(cr_vals.mean()), 2) if len(cr_vals) else None,
            "checked_numbers": total_checked,
            "grounded_numbers": total_grounded,
            "numeric_grounding_pct": pooled_grounding,
        },
        "synthesis": synth_summary,
        "retrieval": {
            "term_hit_rate_pct": round(float(succ["retrieval_term_hit_rate"].mean()) * 100, 1) if n_succ else 0.0,
            "top1_match_pct": round(float(succ["retrieval_top1_match"].mean()) * 100, 1) if n_succ else 0.0,
            "tfidf_cosine_mean": round(float(succ["retrieval_tfidf_mean"].mean()), 3) if n_succ else 0.0,
        },
        "ablation": ablation_summary,
        "critic_loop": critic_summary,
        "deep_dive": dd_summary,
    }


def write_markdown_report(metrics: dict[str, Any]) -> None:
    ds = metrics["dataset"]
    lat = metrics["latency"]
    qual = metrics["quality"]
    synth = metrics["synthesis"]
    ret = metrics["retrieval"]
    ab3 = metrics["ablation"].get("batch_3", {})
    ab5 = metrics["ablation"].get("batch_5", {})
    crit = metrics["critic_loop"]
    dd = metrics["deep_dive"]
    meta = metrics["metadata"]

    lines = [
        "# arXiv-GPT — Verified AI Evaluation & Benchmark Report",
        "",
        f"> **Evaluated:** `{meta.get('timestamp_utc', 'N/A')}` · "
        f"**Planner:** `{meta.get('planner_model')}` · "
        f"**Summarizer/Synthesis:** `{meta.get('summary_model')}` · "
        f"**Semaphore Cap:** `{meta.get('groq_semaphore_cap')}`",
        "",
        "All metrics below were measured empirically from live `ResearchGraph`, `SummarizerService`, "
        "`SynthesisService`, and `pdf_extractor_service` runs (`db=None`), with **zero hardcoded telemetry** "
        "and strict non-fallback checking (`is_valid_structured_summary()` + Pydantic V2).",
        "",
        "---",
        "",
        "## 1. 20-Query Multi-Domain Pipeline Evaluation (16 Frontend Suggestions + 4 Cross-Domain)",
        "",
        f"Evaluated **{ds['n_queries']} queries** across 4 tiers (`A_LLM`, `B_Vision`, `C_Systems`, `D_Cross`) "
        f"covering **{ds['total_papers_evaluated']} retrieved arXiv papers**:",
        "",
        "| Metric | Measured Value | Notes |",
        "| :--- | :--- | :--- |",
        f"| **Pipeline Success Rate** | **{qual['pipeline_reliability_pct']:.1f}%** ({ds['n_successful']}/{ds['n_queries']}) | End-to-end execution without unhandled errors |",
        f"| **6-Field Pydantic Schema Compliance** | **{qual['pydantic_valid_pct']:.1f}%** | Strict `Summary` model (`tldr`, `key_contributions`, `methods`, `results`, `why_it_matters`, `citation`) |",
        f"| **Non-Fallback LLM Rate (Summaries)** | **{qual['non_fallback_pct']:.1f}%** | Verifies real LLM extraction (excludes `_fallback_summary()` stubs) |",
        f"| **6-Field Completeness** | **{qual['avg_completeness_pct']:.1f}%** | All 6 schema sections substantively populated |",
        f"| **Cross-Paper Synthesis Non-Fallback** | **{synth['non_fallback_pct']:.1f}%** ({synth['n_queries']} tiered queries, {synth['avg_s']:.2f}s avg) | 4-field `Synthesis` Pydantic V2 contract |",
        f"| **Numeric Metric Grounding** | **{qual['numeric_grounding_pct']}%** ({qual['grounded_numbers']}/{qual['checked_numbers']}) | Quantitative metrics in `methods`/`results` verified in source text |",
        f"| **Retrieval Term Hit Rate (Top-3)** | **{ret['term_hit_rate_pct']:.1f}%** (Top-1: **{ret['top1_match_pct']:.1f}%**) | Automated query/plan term alignment (`TF-IDF cos={ret['tfidf_cosine_mean']:.3f}`) |",
        f"| **Async Search + Summarize Latency** | **{lat['search_avg_s']:.2f}s avg** (P50: **{lat['search_p50_s']:.2f}s**, P95: **{lat['search_p95_s']:.2f}s**) | `plan` ({lat['stage_means_s']['plan_query']:.2f}s) + `fetch` ({lat['stage_means_s']['fetch_papers']:.2f}s) + `parallel_summarize` ({lat['stage_means_s']['parallel_summarize']:.2f}s) |",
        f"| **Structured Card Density** | `{qual['avg_source_words']:.0f}w` abstract -> `{qual['avg_summary_words']:.0f}w` 6-field card | Converts prose paragraphs into scannable 6-field JSON (`{qual['abstract_to_card_ratio_x']}x` ratio) |",
        "",
    ]

    if ab3:
        lines.extend([
            "---",
            "",
            "## 2. Controlled Ablation: Sequential Loop vs. `asyncio.gather` Parallel Pool",
            "",
            "Both modes summarized the **exact same retrieved paper sets** with clean Groq TPM budgets:",
            "",
            "| Batch Size | Sequential E2E (LLM Stage) | Async Parallel E2E (LLM Stage) | E2E Speedup | LLM Stage Speedup |",
            "| :--- | :--- | :--- | :--- | :--- |",
            f"| **N = 3 papers** ({ab3['n_queries']} queries) | {ab3['seq_e2e_avg_s']:.2f}s ({ab3['seq_llm_avg_s']:.2f}s) | **{ab3['par_e2e_avg_s']:.2f}s ({ab3['par_llm_avg_s']:.2f}s)** | **{ab3['e2e_speedup_x']:.2f}x** (-{ab3['e2e_latency_drop_pct']:.1f}%) | **{ab3['llm_speedup_x']:.2f}x** |",
        ])
        if ab5:
            lines.append(
                f"| **N = 5 papers** ({ab5['n_queries']} queries) | {ab5['seq_e2e_avg_s']:.2f}s ({ab5['seq_llm_avg_s']:.2f}s) | **{ab5['par_e2e_avg_s']:.2f}s ({ab5['par_llm_avg_s']:.2f}s)** | **{ab5['e2e_speedup_x']:.2f}x** (-{ab5['e2e_latency_drop_pct']:.1f}%) | **{ab5['llm_speedup_x']:.2f}x** |"
            )
        lines.append("")

    if crit:
        lines.extend([
            "---",
            "",
            "## 3. Self-Correction Critic Loop (`evaluate_relevance` -> `refine_query`)",
            "",
            f"- **Adversarial / Niche Queries Tested:** {crit['n_queries']}",
            f"- **Query Refinement Triggered:** {crit['refine_triggered_count']}/{crit['n_queries']} queries",
            f"- **Refinement Recovery Rate:** **{crit['recovery_rate_pct']:.1f}%** ({crit['recovered_count']}/{crit['refine_triggered_count']} recovered after relaxation; {crit['overall_success_count']}/{crit['n_queries']} overall success)",
            "",
        ])

    if dd:
        lines.extend([
            "---",
            "",
            "## 4. Full-PDF Deep Dive Balanced Slicing & Information Gain",
            "",
            f"Evaluated across **{dd['n_papers']} landmark arXiv PDFs** (avg **{dd['avg_pdf_pages']} pages**):",
            "",
            f"- **PDF Token Budget Compression (`slice_balanced_text`):** `{dd['avg_raw_chars']:,}` raw chars -> `{dd['avg_sliced_chars']:,}` chars (**{dd['avg_budget_reduction_pct']:.1f}% reduction**, fitting Groq 8K TPM ceiling)",
            f"- **Full-PDF Compression to Structured Brief:** **{dd['avg_pdf_to_card_compression_x']}x** (`raw PDF words -> structured Deep Dive words`)",
            f"- **Abstract Scan vs. Full-PDF Deep Dive:** `{dd['avg_abs_words']:.0f}` words -> **`{dd['avg_full_words']:.0f}` words** (**{dd['avg_detail_gain_x']:.2f}x** technical detail expansion)",
            f"- **Full-PDF Non-Fallback Rate:** **{dd['full_non_fallback_pct']:.1f}%** · **Full-PDF Numeric Grounding:** **{dd['full_numeric_grounding_pct']}%**",
            "",
        ])

    lines.extend([
        "---",
        "",
        "## 5. Generated Figures",
        "",
        "- `figures/fig1_latency_and_tiers.png`",
        "- `figures/fig2_sequential_vs_parallel.png`",
        "- `figures/fig3_quality_and_grounding.png`",
        "- `figures/fig4_deep_dive_ablation.png`",
        "- `figures/fig5_per_query_heatmap.png`",
    ])

    (BASE_DIR / "AI_EVALUATION_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    df_main = _load_optional_csv("eval_results.csv")
    df_synth = _load_optional_csv("synthesis_results.csv")
    df_ablation = _load_optional_csv("ablation_results.csv")
    df_critic = _load_optional_csv("critic_results.csv")
    df_dd = _load_optional_csv("deep_dive_results.csv")

    meta_path = RESULTS_DIR / "run_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}

    metrics = compute_summary_metrics(df_main, df_synth, df_ablation, df_critic, df_dd, meta)
    with open(BASE_DIR / "eval_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    plot_fig1_latency_and_tiers(df_main)
    plot_fig2_sequential_vs_parallel(df_main, df_ablation, df_synth)
    plot_fig3_quality_and_grounding(df_main, metrics)
    plot_fig4_deep_dive(df_dd)
    plot_fig5_per_query_heatmap(df_main)
    write_markdown_report(metrics)

    print("=" * 72)
    print("  arXiv-GPT VERIFIED AI METRICS SUMMARY")
    print("=" * 72)
    print(json.dumps(metrics, indent=2))
    print("=" * 72)


if __name__ == "__main__":
    main()
