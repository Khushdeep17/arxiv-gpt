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

  test("displays self-corrected badge and toggles execution trace viewer", () => {
    render(
      <SynthesisCard
        synthesis={mockSynthesis}
        optimizedQuery="quantum error correction"
        executionTrace={mockExecutionTrace}
      />
    );

    expect(screen.getByText(/Self-Corrected/i)).toBeInTheDocument();

    const traceButton = screen.getByRole("button", { name: /state graph trace/i });
    expect(traceButton).toBeInTheDocument();

    // Click to open trace drawer
    fireEvent.click(traceButton);
    expect(screen.getByText("planner")).toBeInTheDocument();
    expect(screen.getByText("refine_query")).toBeInTheDocument();
    expect(screen.getByText("synthesizer")).toBeInTheDocument();
  });
});
