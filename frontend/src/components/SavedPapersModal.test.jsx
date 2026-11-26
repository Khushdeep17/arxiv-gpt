import React from "react";
import { render, screen, fireEvent, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import SavedPapersModal from "./SavedPapersModal";

describe("SavedPapersModal Sidebar Component", () => {
  const abstractSavedPaper = {
    saved_id: "s1",
    paper_id: "p1",
    title: "FAIR-RAG: Faithful Adaptive Iterative Refinement",
    authors: ["Mohammad Asl", "Behrooz Minaei"],
    published: "2025-10-25",
    category: "cs.CL",
    url: "https://arxiv.org/pdf/2510.22344v1",
    abstract: "We introduce a dynamic RAG pipeline with iterative evidence assessment.",
    analysis_source: "abstract",
    summary: {
      tldr: "Brief abstract overview of FAIR-RAG.",
      key_contributions: ["**SEA Module:** Audits evidence against checklists."],
      methods: ["Iterative refinement loop"],
      results: ["HotpotQA gains F1 of 0.453 and +8.3 points."],
      why_it_matters: "Improves faithfulness. Limitations & Caveats: Adds retrieval latency.",
      citation: "Asl et al., 2025",
    },
  };

  const fullSavedPaper = {
    saved_id: "s2",
    paper_id: "p2",
    title: "FlashAttention-3: Fast and Accurate Attention",
    authors: ["Jay Shah", "Tri Dao"],
    published: "2024-07-11",
    category: "cs.LG",
    url: "https://arxiv.org/pdf/2407.08608v1",
    abstract: "Hopper warp specialization for faster attention.",
    analysis_source: "full_pdf",
    abstract_summary: {
      tldr: "Quick FlashAttention-3 abstract scan.",
      key_contributions: ["Abstract C1"],
      methods: ["Abstract M1"],
      results: ["Abstract R1"],
      why_it_matters: "Abstract significance.",
      citation: "Shah et al., 2024",
    },
    full_summary: {
      tldr: "Comprehensive Deep Dive overview of FlashAttention-3.",
      key_contributions: ["**Asynchrony:** Overlaps WGMMA and TMA transfers."],
      methods: ["Block quantization"],
      results: ["1.5-2.0x speedup reaching 740 TFLOPs/s"],
      why_it_matters: "Scales long-context training.",
      citation: "Shah et al., 2024",
    },
    summary: {
      tldr: "Comprehensive Deep Dive overview of FlashAttention-3.",
      key_contributions: ["**Asynchrony:** Overlaps WGMMA and TMA transfers."],
      methods: ["Block quantization"],
      results: ["1.5-2.0x speedup reaching 740 TFLOPs/s"],
      why_it_matters: "Scales long-context training.",
      citation: "Shah et al., 2024",
    },
  };

  test("renders saved papers with workspace card UI without Deep Dive, Meta-Synthesis, or Compile PDF Report actions", () => {
    const onRemovePaper = jest.fn();
    const onSwitchVersion = jest.fn();

    render(
      <SavedPapersModal
        isOpen={true}
        onClose={jest.fn()}
        savedPapers={[abstractSavedPaper, fullSavedPaper]}
        onRemovePaper={onRemovePaper}
        onSwitchVersion={onSwitchVersion}
      />
    );

    // Ensure Meta-Synthesis, Compile PDF Report, and Deep Dive trigger button are omitted
    expect(screen.queryByRole("button", { name: /Generate Meta-Synthesis/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Compile PDF Report/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Deep Dive$/i })).not.toBeInTheDocument();

    // Collapsed by default until expanded
    expect(screen.getByText(/FAIR-RAG: Faithful Adaptive Iterative Refinement/i)).toBeInTheDocument();
    expect(screen.queryByText("SEA Module:")).not.toBeInTheDocument();

    // Expand Paper 1 -> formatted insights render cleanly
    const card1 = screen
      .getByRole("heading", { name: /FAIR-RAG: Faithful Adaptive Iterative Refinement/i })
      .closest("article");
    fireEvent.click(within(card1).getByRole("button", { name: /Show Contributions, Methods & Results/i }));
    expect(screen.getByText("SEA Module:")).toHaveClass("font-semibold");
    expect(screen.getByText("F1 of 0.453")).toBeInTheDocument();
    expect(screen.getByText(/Limitations & Caveats:/i)).toBeInTheDocument();

    // Paper 2 version switcher still switches between stored versions cleanly
    const card2 = screen
      .getByRole("heading", { name: /FlashAttention-3: Fast and Accurate Attention/i })
      .closest("article");
    fireEvent.click(within(card2).getByRole("button", { name: /Abstract Scan/i }));
    expect(onSwitchVersion).toHaveBeenCalledWith(fullSavedPaper, "abstract");

    // Search filter narrows saved papers
    fireEvent.change(screen.getByRole("searchbox", { name: /Filter saved papers/i }), {
      target: { value: "FlashAttention" },
    });
    expect(
      screen.queryByRole("heading", { name: /FAIR-RAG: Faithful Adaptive Iterative Refinement/i })
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: /FlashAttention-3: Fast and Accurate Attention/i })
    ).toBeInTheDocument();

    // Clear filter and remove Paper 2
    fireEvent.click(screen.getByRole("button", { name: /Clear saved filter/i }));
    const refreshedCard2 = screen
      .getByRole("heading", { name: /FlashAttention-3: Fast and Accurate Attention/i })
      .closest("article");
    fireEvent.click(within(refreshedCard2).getByRole("button", { name: /Remove from saved papers/i }));
    expect(onRemovePaper).toHaveBeenCalledWith(fullSavedPaper);
  });
});
