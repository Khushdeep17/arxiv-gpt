import React from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import "@testing-library/jest-dom";
import SynthesisCard from "./SynthesisCard";

describe("SynthesisCard Component", () => {
  const mockSynthesis = {
    executive_summary: "Multi-paper breakthrough in quantum computing algorithms.",
    consensus: [
      "All models agree error mitigation is required.",
      "Scalability depends on cryogenic control stability.",
    ],
    contrasts: [
      "Paper 1 uses topological qubits while Paper 2 uses superconducting circuits.",
    ],
    open_gaps: [
      "High thermal overhead remains unsolved in large arrays.",
    ],
  };

  const mockExecutionTrace = [
    { node: "planner", status: "completed", message: "Optimized query" },
    { node: "refine_query", status: "completed", message: "Query refined" },
    { node: "synthesizer", status: "completed", message: "Cross-synthesis complete" },
  ];

  test("renders null when synthesis is missing", () => {
    const { container } = render(<SynthesisCard synthesis={null} />);
    expect(container.firstChild).toBeNull();
  });

  test("renders executive summary, consensus, contrasts, and open gaps", () => {
    render(
      <SynthesisCard
        synthesis={mockSynthesis}
        optimizedQuery="quantum error correction"
      />
    );

    expect(screen.getByText(/Cross-Document Comparative Synthesis/i)).toBeInTheDocument();
    expect(
      screen.getByText("Multi-paper breakthrough in quantum computing algorithms.")
    ).toBeInTheDocument();
    expect(
      screen.getByText("All models agree error mitigation is required.")
    ).toBeInTheDocument();
    expect(
      screen.getByText("Paper 1 uses topological qubits while Paper 2 uses superconducting circuits.")
    ).toBeInTheDocument();
    expect(
      screen.getByText("High thermal overhead remains unsolved in large arrays.")
    ).toBeInTheDocument();
  });

  test("renders clean meta-review badge and structure without debug clutter", () => {
    render(<SynthesisCard synthesis={mockSynthesis} />);

    expect(screen.getByText(/Comparative Meta-Review/i)).toBeInTheDocument();
    expect(screen.getByText(/Consensus & Patterns/i)).toBeInTheDocument();
    expect(screen.getByText(/Contrasts & Trade-offs/i)).toBeInTheDocument();
    expect(screen.getByText(/Open Research Gaps/i)).toBeInTheDocument();

    // Debug elements must not exist
    expect(screen.queryByText(/Autonomous Execution Timeline/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Targeted arXiv Query/i)).not.toBeInTheDocument();
  });

  test("copies comparative synthesis as structured Markdown", async () => {
    Object.assign(navigator, {
      clipboard: {
        writeText: jest.fn().mockResolvedValue(undefined),
      },
    });

    render(<SynthesisCard synthesis={mockSynthesis} />);

    fireEvent.click(screen.getByRole("button", { name: /Copy Markdown/i }));
    expect(await screen.findByText(/Markdown Copied/i)).toBeInTheDocument();
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining("## Executive Meta-Review")
    );
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining("### Open Research Gaps")
    );
  });
});
