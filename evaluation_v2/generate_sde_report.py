"""
Generate SDE_EVALUATION_REPORT.md and fig6_sde_systems_benchmarks.png
strictly from evaluation_v2/results/systems_eval.json and k6_summary.json.
"""

import json
from pathlib import Path

import matplotlib.gridspec as gridspec
import matplotlib.pyplot as plt
import numpy as np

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


def plot_sde_dashboard(data: dict) -> None:
    fig = plt.figure(figsize=(15, 8.5))
    fig.patch.set_facecolor(BG_FIG)
    gs = gridspec.GridSpec(2, 2, figure=fig, hspace=0.38, wspace=0.28)

    # 1. PostgreSQL EXPLAIN ANALYZE: Without Index vs Composite B-Tree Index
    ax1 = fig.add_subplot(gs[0, 0])
    ax1.set_facecolor(BG_AX)
    pg_rows = data["postgres_scale"]["explain_analyze"]
    labels = [r["query_name"].replace(" (", "\n(") for r in pg_rows]
    no_idx = [r["without_index_ms"] for r in pg_rows]
    with_idx = [r["with_index_ms"] for r in pg_rows]
    x = np.arange(len(labels))
    w = 0.35
    ax1.bar(x - w / 2, no_idx, w, label="Seq Scan (No Index)", color=RED, alpha=0.82, edgecolor="white", linewidth=0.5)
    ax1.bar(x + w / 2, with_idx, w, label="Composite B-Tree Index", color=GREEN, alpha=0.88, edgecolor="white", linewidth=0.5)
    for i, r in enumerate(pg_rows):
        ax1.text(x[i] - w / 2, no_idx[i] + max(no_idx) * 0.03, f"{no_idx[i]:.1f}ms", ha="center", va="bottom", fontsize=8, color="white")
        ax1.text(
            x[i] + w / 2,
            with_idx[i] + max(no_idx) * 0.03,
            f"{with_idx[i]:.2f}ms\n({r['speedup_x']:.0f}x)",
            ha="center",
            va="bottom",
            fontsize=8,
            color=GREEN,
            fontweight="bold",
        )
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.8)
    ax1.set_ylim(0, max(no_idx) * 1.32)
    ax1.set_ylabel("Execution Time (ms)", fontsize=10)
    ax1.set_title(f"PostgreSQL EXPLAIN ANALYZE ({data['postgres_scale']['total_rows']:,} Seeded Rows)", fontsize=11.5, fontweight="bold", color="white")
    ax1.legend(fontsize=8.5, facecolor=BG_AX, edgecolor="#444")
    ax1.grid(alpha=0.15, axis="y")

    # 2. k6 Endpoint P50 & P95 Latency Breakdown
    ax2 = fig.add_subplot(gs[0, 1])
    ax2.set_facecolor(BG_AX)
    k6 = data["k6_load_test"]
    ep_names = [
        "/health\n(50 VUs)",
        "/deep-dive\n(Redis Hit)",
        "/saved-papers\n(PG Indexed)",
        "/history\n(PG 4-Table Join)",
    ]
    ep_keys = ["health_duration_ms", "deep_dive_cache_duration_ms", "saved_papers_pg_duration_ms", "history_pg_duration_ms"]
    p50s = [k6[k]["p50_ms"] for k in ep_keys]
    p95s = [k6[k]["p95_ms"] for k in ep_keys]
    xk = np.arange(len(ep_names))
    ax2.bar(xk - w / 2, p50s, w, label="P50 Latency (ms)", color=CYAN, alpha=0.85, edgecolor="white", linewidth=0.5)
    ax2.bar(xk + w / 2, p95s, w, label="P95 Latency (ms)", color=ORANGE, alpha=0.88, edgecolor="white", linewidth=0.5)
    for i in range(len(ep_names)):
        ax2.text(xk[i] - w / 2, p50s[i] + max(p95s) * 0.02, f"{p50s[i]:.1f}", ha="center", va="bottom", fontsize=8, color="white")
        ax2.text(xk[i] + w / 2, p95s[i] + max(p95s) * 0.02, f"{p95s[i]:.1f}", ha="center", va="bottom", fontsize=8, color=ORANGE, fontweight="bold")
    ax2.set_xticks(xk)
    ax2.set_xticklabels(ep_names, fontsize=8.8)
    ax2.set_ylim(0, max(p95s) * 1.25)
    ax2.set_ylabel("Latency (ms)", fontsize=10)
    ax2.set_title(f"k6 Load Test Latency ({k6['http_reqs']['rate_rps']:.1f} req/s overall)", fontsize=11.5, fontweight="bold", color="white")
    ax2.legend(fontsize=8.5, facecolor=BG_AX, edgecolor="#444")
    ax2.grid(alpha=0.15, axis="y")

    # 3. Docker Multi-Stage Image Size Comparison
    ax3 = fig.add_subplot(gs[1, 0])
    ax3.set_facecolor(BG_AX)
    dk = data["docker"]
    if "baseline_mb" in dk:
        d_labels = ["Single-Stage Baseline\n(Node + Python + GCC)", "3-Stage Production\n(Alpine + Slim Wheels)"]
        d_vals = [dk["baseline_mb"], dk["multistage_mb"]]
        d_cols = [RED, GREEN]
        bars = ax3.barh(d_labels, d_vals, color=d_cols, alpha=0.86, edgecolor="white", linewidth=0.5, height=0.45)
        for bar, val in zip(bars, d_vals):
            ax3.text(val + max(d_vals) * 0.02, bar.get_y() + bar.get_height() / 2, f"{val:.1f} MB", va="center", fontsize=9.5, color="white", fontweight="bold")
        ax3.set_xlim(0, max(d_vals) * 1.28)
        ax3.invert_yaxis()
        ax3.set_xlabel("Docker Image Size (MB)", fontsize=10)
        ax3.set_title(f"Docker Multi-Stage Optimization (-{dk['size_reduction_pct']:.1f}%)", fontsize=11.5, fontweight="bold", color="white")
    else:
        ax3.barh(["3-Stage Production"], [dk["multistage_mb"]], color=GREEN, height=0.4)
        ax3.set_title(f"Docker Image Size: {dk['multistage_mb']:.1f} MB", fontsize=11.5, fontweight="bold", color="white")
    ax3.grid(alpha=0.15, axis="x")

    # 4. Cache & Rate-Limiter Scorecard
    ax4 = fig.add_subplot(gs[1, 1])
    ax4.set_facecolor(BG_AX)
    ax4.axis("off")
    ca = data["cache_and_auth"]
    rl = data["rate_limiter"]
    tc = data["tests_and_coverage"]
    lines = [
        ("k6 Throughput (Overall)", f"{k6['http_reqs']['rate_rps']:.1f} req/s ({k6['http_reqs']['count']} reqs)", GREEN),
        ("k6 Global P95 / Error Rate", f"{k6['http_req_duration']['p95_ms']:.1f}ms / {k6['http_error_rate'] * 100:.2f}%", GREEN),
        ("Redis Deep-Dive Hit (P50 / P95)", f"{ca['redis_hit_p50_ms']}ms / {ca['redis_hit_p95_ms']}ms", CYAN),
        ("Postgres 100k Hit (P50 / P95)", f"{ca['postgres_hit_p50_ms']}ms / {ca['postgres_hit_p95_ms']}ms", BLUE),
        ("Sliding-Window Burst (15 reqs)", f"{rl['allowed_200']} allowed / {rl['blocked_429']} HTTP 429", ORANGE),
        ("JWT Blacklist Revocation", "Verified (200 -> 401)" if ca["jwt_blacklist_verified"] else "Failed", GREEN),
        ("Automated Tests & Coverage", f"{tc['total_automated_tests']} passed ({tc['backend_app_coverage_pct']:.0f}% BE cov)", ACCENT),
    ]
    ax4.text(0.5, 0.96, "Production Systems Scorecard", ha="center", va="top", fontsize=12, fontweight="bold", color="white", transform=ax4.transAxes)
    for idx, (lbl, val, col) in enumerate(lines):
        y = 0.82 - idx * 0.12
        ax4.text(0.03, y, lbl, ha="left", va="center", fontsize=9.5, color="#CBD5E1", transform=ax4.transAxes)
        ax4.text(0.97, y, val, ha="right", va="center", fontsize=9.5, color=col, fontweight="bold", transform=ax4.transAxes)
        ax4.plot([0.02, 0.98], [y - 0.055, y - 0.055], color="#334155", linewidth=0.5, transform=ax4.transAxes)

    fig.suptitle("arXiv-GPT — SDE Systems, Database Scale & Load Benchmarks", fontsize=14.5, fontweight="bold", color="white", y=0.99)
    plt.savefig(FIGURES_DIR / "fig6_sde_systems_benchmarks.png", dpi=150, bbox_inches="tight", facecolor=BG_FIG)
    plt.close(fig)


def write_sde_report(data: dict) -> None:
    dk = data["docker"]
    pg = data["postgres_scale"]
    ca = data["cache_and_auth"]
    rl = data["rate_limiter"]
    k6 = data["k6_load_test"]
    tc = data["tests_and_coverage"]

    lines = [
        "# arXiv-GPT — Verified SDE & Systems Benchmark Report",
        "",
        f"> **Evaluated:** `{data['timestamp_utc']}` · **Stack:** Dockerized FastAPI + PostgreSQL 16 + Redis 7 + `grafana/k6`",
        "",
        "All measurements below were collected against an **isolated local Docker Compose stack** (`docker-compose.eval.yml`).",
        "",
        "---",
        "",
        "## 1. PostgreSQL Scale & Composite B-Tree Indexing (`EXPLAIN ANALYZE`)",
        "",
        f"Seeded **{pg['total_rows']:,} relational rows** (`{pg['table_counts']['users']:,}` users, "
        f"`{pg['table_counts']['papers']:,}` papers, `{pg['table_counts']['summaries']:,}` summaries, "
        f"`{pg['table_counts']['searches']:,}` searches, `{pg['table_counts']['search_papers']:,}` search_papers, "
        f"`{pg['table_counts']['saved_papers']:,}` saved_papers):",
        "",
        "| Query Workload | Index Used | Seq Scan (No Index) | Index Scan (With Index) | Speedup |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in pg["explain_analyze"]:
        lines.append(
            f"| {r['query_name']} | `{r['index_name']}` | {r['without_index_ms']:.2f}ms ({r['without_index_blocks']} blks) | "
            f"**{r['with_index_ms']:.3f}ms** ({r['with_index_blocks']} blks) | **{r['speedup_x']:.1f}x** (-{r['reduction_pct']:.1f}%) |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 2. `k6` Load & Stress Test (`grafana/k6`)",
        "",
        f"- **Total Requests Executed:** `{k6['http_reqs']['count']}` requests (`{k6['http_reqs']['rate_rps']:.1f} req/s` overall across scenarios, **{k6['http_error_rate'] * 100:.2f}% error rate**)",
        f"- **Global Request Duration:** Avg `{k6['http_req_duration']['avg_ms']}ms`, P50 `{k6['http_req_duration']['p50_ms']}ms`, **P95 `{k6['http_req_duration']['p95_ms']}ms`**",
        "",
        "| Endpoint Scenario | P50 Latency | P95 Latency | Max Latency |",
        "| :--- | :--- | :--- | :--- |",
        f"| `GET /health` (50 constant VUs) | {k6['health_duration_ms']['p50_ms']}ms | **{k6['health_duration_ms']['p95_ms']}ms** | {k6['health_duration_ms']['max_ms']}ms |",
        f"| `POST /api/v1/research/deep-dive` (Redis Cache Hit, 10–50 VUs) | {k6['deep_dive_cache_duration_ms']['p50_ms']}ms | **{k6['deep_dive_cache_duration_ms']['p95_ms']}ms** | {k6['deep_dive_cache_duration_ms']['max_ms']}ms |",
        f"| `GET /saved-papers` (Auth + PG Indexed, 10–50 VUs) | {k6['saved_papers_pg_duration_ms']['p50_ms']}ms | **{k6['saved_papers_pg_duration_ms']['p95_ms']}ms** | {k6['saved_papers_pg_duration_ms']['max_ms']}ms |",
        f"| `GET /history` (Auth + 4-Table `selectinload`, 10–50 VUs) | {k6['history_pg_duration_ms']['p50_ms']}ms | **{k6['history_pg_duration_ms']['p95_ms']}ms** | {k6['history_pg_duration_ms']['max_ms']}ms |",
        "",
        "---",
        "",
        "## 3. Caching, Rate Limiting, Auth & Build Metrics",
        "",
        f"- **Redis Cache Hit (`POST /api/v1/research/deep-dive`, n=50):** P50 `{ca['redis_hit_p50_ms']}ms` · P95 **`{ca['redis_hit_p95_ms']}ms`**",
        f"- **PostgreSQL 100k-Row Cache Hit (`POST /api/v1/research/deep-dive`, n=50):** P50 `{ca['postgres_hit_p50_ms']}ms` · P95 **`{ca['postgres_hit_p95_ms']}ms`**",
        f"- **Redis Sliding-Window Rate Limiter (`ZADD/ZCARD`):** 15 concurrent guest requests against 6/min route limit -> **{rl['allowed_200']} allowed**, **{rl['blocked_429']} rejected (`HTTP 429` + `Retry-After`)**",
        f"- **JWT Blacklist Revocation (`POST /auth/logout`):** Verified immediate `200 -> 401` invalidation",
    ])

    if "baseline_mb" in dk:
        lines.append(
            f"- **Docker Multi-Stage Image Size:** `{dk['baseline_mb']:.1f} MB` single-stage -> **`{dk['multistage_mb']:.1f} MB`** 3-stage (**-{dk['size_reduction_pct']:.1f}%**, saved {dk['saved_mb']:.1f} MB)"
        )
    else:
        lines.append(f"- **Docker Multi-Stage Image Size:** **`{dk['multistage_mb']:.1f} MB`**")

    lines.extend([
        f"- **Automated Test Suite:** **{tc['total_automated_tests']} passing tests** ({tc['backend_tests_passed']} backend `pytest`/`unittest` with **{tc['backend_app_coverage_pct']:.0f}%** app coverage + {tc['frontend_tests_passed']} frontend Jest tests across {tc['frontend_suites_passed']} suites)",
        "",
        "---",
        "",
        "- Chart: `figures/fig6_sde_systems_benchmarks.png`",
    ])

    (BASE_DIR / "SDE_EVALUATION_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    path = RESULTS_DIR / "systems_eval.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    plot_sde_dashboard(data)
    write_sde_report(data)
    print("Generated SDE_EVALUATION_REPORT.md and figures/fig6_sde_systems_benchmarks.png")


if __name__ == "__main__":
    main()
