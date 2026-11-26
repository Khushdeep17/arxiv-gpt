import React from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import "@testing-library/jest-dom";
import PaperCard from "./PaperCard";

describe("PaperCard Component", () => {
  const samplePaper = {
    title: "Attention Is All You Need",
    authors: ["Ashish Vaswani", "Noam Shazeer"],
    published: "2017-06-12",
    category: "cs.CL",
    url: "https://arxiv.org/pdf/1706.03762v7",
    abstract: "We propose a new simple network architecture, the Transformer, based solely on attention mechanisms.",
    analysis_source: "full_pdf",
    summary: {
      tldr: "Introduces the Transformer architecture relying purely on self-attention.",
      key_contributions: ["Self-attention mechanism", "Multi-head attention"],
      methods: ["Scaled dot-product attention"],
      results: ["Achieves 28.4 BLEU and 2.5x faster training on WMT14"],
      why_it_matters: "Backbone of modern large language models.",
      citation: "Ashish Vaswani et al., 2017",
    },
  };

  beforeEach(() => {
    Object.assign(navigator, {
      clipboard: {
        writeText: jest.fn().mockResolvedValue(undefined),
      },
    });
  });

  test("expands the first paper by default and toggles detailed breakdown", () => {
    render(<PaperCard paper={samplePaper} index={1} />);

    expect(screen.getByText(/Self-attention mechanism/i)).toBeInTheDocument();
    const toggleBtn = screen.getByRole("button", { name: /Hide Detailed Breakdown/i });
    fireEvent.click(toggleBtn);
    expect(screen.queryByText(/Self-attention mechanism/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Show Contributions, Methods & Results/i })).toBeInTheDocument();
  });

  test("collapses subsequent papers by default", () => {
    render(<PaperCard paper={samplePaper} index={2} />);
    expect(screen.queryByText(/Self-attention mechanism/i)).not.toBeInTheDocument();
  });

  test("copies formatted BibTeX entry and triggers save callback", async () => {
    const onToggleSave = jest.fn();
    render(<PaperCard paper={samplePaper} index={1} isSaved={false} onToggleSave={onToggleSave} />);

    fireEvent.click(screen.getByRole("button", { name: /Save paper/i }));
    expect(onToggleSave).toHaveBeenCalledWith(samplePaper);

    fireEvent.click(screen.getByRole("button", { name: /Copy BibTeX/i }));
    expect(await screen.findByText(/BibTeX Copied/i)).toBeInTheDocument();
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining("@article{vaswani2017attention")
    );
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining("arXiv preprint arXiv:1706.03762v7")
    );
  });

  test("renders source badge, bold markdown/plain headings, highlighted metrics, caveats split, and toggles abstract", () => {
    const richPaper = {
      ...samplePaper,
      summary: {
        ...samplePaper.summary,
        key_contributions: ["**Structured Evidence Assessment (SEA):** Audits retrieved chunks."],
        methods: ["Scaled Dot-Product: Computes attention weights in parallel."],
        results: ["FAIR-RAG achieves an F1 of 0.453 and +8.3 points over 2.5x baseline."],
        why_it_matters: "Improves multi-hop faithfulness. Limitations & Caveats: Adds retrieval latency.",
      },
    };
    render(<PaperCard paper={richPaper} index={1} />);

    expect(screen.getByText(/Full PDF Deep Dive/i)).toBeInTheDocument();
    expect(screen.getByText("Structured Evidence Assessment (SEA):")).toHaveClass("font-semibold");
    expect(screen.getByText("Scaled Dot-Product:")).toHaveClass("font-semibold");
    expect(screen.queryByText(/\*\*/)).not.toBeInTheDocument();
    expect(screen.getByText("F1 of 0.453")).toBeInTheDocument();
    expect(screen.getByText("+8.3 points")).toBeInTheDocument();
    expect(screen.getByText("2.5x")).toBeInTheDocument();
    expect(screen.getByText(/Limitations & Caveats:/i)).toBeInTheDocument();
    expect(screen.getByText(/Adds retrieval latency/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Deep Dive/i })).not.toBeInTheDocument();

    const abstractBtn = screen.getByRole("button", { name: /View Original Abstract/i });
    fireEvent.click(abstractBtn);
    expect(screen.getByText(/We propose a new simple network architecture/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Hide Original Abstract/i })).toBeInTheDocument();
  });

  test("renders individual Deep Dive button for abstract paper and invokes callback", () => {
    const abstractPaper = { ...samplePaper, analysis_source: "abstract" };
    const onDeepDive = jest.fn();
    render(<PaperCard paper={abstractPaper} index={2} onDeepDive={onDeepDive} />);

    expect(screen.getByText(/Abstract Scan/i)).toBeInTheDocument();
    const deepDiveBtn = screen.getByRole("button", { name: /Deep Dive/i });
    fireEvent.click(deepDiveBtn);
    expect(onDeepDive).toHaveBeenCalledTimes(1);
    expect(onDeepDive).toHaveBeenCalledWith(abstractPaper);
  });

  test("renders two-way version switcher when both abstract and full summaries exist", () => {
    const dualPaper = {
      ...samplePaper,
      analysis_source: "full_pdf",
      abstract_summary: { ...samplePaper.summary, tldr: "Quick abstract TLDR" },
      full_summary: samplePaper.summary,
    };
    const onSwitchVersion = jest.fn();
    render(<PaperCard paper={dualPaper} index={1} onSwitchVersion={onSwitchVersion} />);

    const group = screen.getByRole("group", { name: /Summary depth version/i });
    expect(group).toBeInTheDocument();

    const absBtn = screen.getByRole("button", { name: /Abstract Scan/i });
    fireEvent.click(absBtn);
    expect(onSwitchVersion).toHaveBeenCalledWith(dualPaper, "abstract");
  });
});
