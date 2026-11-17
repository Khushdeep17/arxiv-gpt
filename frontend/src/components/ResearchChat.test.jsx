import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import ResearchChat from "./ResearchChat";

// Mock API
jest.mock("../services/api", () => ({
  sendChatMessage: jest.fn(),
  fetchChatHistory: jest.fn(),
  formatApiError: (err, fallback) => fallback || "API Error",
}));

const { sendChatMessage, fetchChatHistory } = require("../services/api");

beforeAll(() => {
  window.HTMLElement.prototype.scrollIntoView = jest.fn();
  window.HTMLElement.prototype.scrollTo = jest.fn();
});

describe("ResearchChat Component", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("renders null when searchId is not provided", () => {
    const { container } = render(<ResearchChat searchId={null} />);
    expect(container.firstChild).toBeNull();
  });

  test("renders header and suggested questions on empty history", async () => {
    fetchChatHistory.mockResolvedValueOnce({ data: [] });

    render(<ResearchChat searchId="test-search-123" paperCount={3} />);

    expect(screen.getByText(/Conversational Research Memory/i)).toBeInTheDocument();
    expect(screen.getByText(/Grounded Q&A/i)).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Suggested Deep-Dive Questions/i)).toBeInTheDocument();
      expect(screen.getByText(/Compare the methodologies across these papers/i)).toBeInTheDocument();
    });
  });

  test("renders existing history with citations", async () => {
    fetchChatHistory.mockResolvedValueOnce({
      data: [
        {
          id: "msg-1",
          role: "user",
          content: "What is the key algorithm in Paper 1?",
          citations: [],
        },
        {
          id: "msg-2",
          role: "assistant",
          content: "The authors proposed a state-of-the-art policy gradient method.",
          citations: ["Paper 1: Policy Gradients for LLMs (2024)"],
        },
      ],
    });

    render(<ResearchChat searchId="test-search-123" paperCount={2} />);

    await waitFor(() => {
      expect(screen.getByText("What is the key algorithm in Paper 1?")).toBeInTheDocument();
      expect(
        screen.getByText("The authors proposed a state-of-the-art policy gradient method.")
      ).toBeInTheDocument();
      expect(
        screen.getByText("Paper 1: Policy Gradients for LLMs (2024)")
      ).toBeInTheDocument();
    });
  });

  test("submitting a message calls sendChatMessage and displays new response", async () => {
    fetchChatHistory.mockResolvedValueOnce({ data: [] });
    sendChatMessage.mockResolvedValueOnce({
      data: {
        id: "msg-assistant",
        role: "assistant",
        content: "Here is the comparative breakdown of the papers.",
        citations: ["Paper A", "Paper B"],
      },
    });

    render(<ResearchChat searchId="test-search-123" paperCount={2} />);

    await waitFor(() => {
      expect(screen.getByText(/Suggested Deep-Dive Questions/i)).toBeInTheDocument();
    });

    const input = screen.getByPlaceholderText(/Ask a question about these papers/i);
    const sendButton = screen.getByRole("button", { name: /send message/i });

    fireEvent.change(input, { target: { value: "How do their benchmarks compare?" } });
    fireEvent.click(sendButton);

    expect(screen.getByText("How do their benchmarks compare?")).toBeInTheDocument();

    await waitFor(() => {
      expect(sendChatMessage).toHaveBeenCalledWith(
        "test-search-123",
        "How do their benchmarks compare?"
      );
      expect(
        screen.getByText("Here is the comparative breakdown of the papers.")
      ).toBeInTheDocument();
    });
  });

  test("clicking a suggested question submits it immediately", async () => {
    fetchChatHistory.mockResolvedValueOnce({ data: [] });
    sendChatMessage.mockResolvedValueOnce({
      data: {
        id: "msg-suggested-reply",
        role: "assistant",
        content: "Methodologies rely on Transformer-based reinforcement learning.",
        citations: [],
      },
    });

    render(<ResearchChat searchId="test-search-123" paperCount={3} />);

    await waitFor(() => {
      expect(screen.getByText(/Compare the methodologies across these papers/i)).toBeInTheDocument();
    });

    const suggestionBtn = screen.getByText(/Compare the methodologies across these papers/i);
    fireEvent.click(suggestionBtn);

    await waitFor(() => {
      expect(sendChatMessage).toHaveBeenCalledWith(
        "test-search-123",
        "Compare the methodologies across these papers."
      );
      expect(
        screen.getByText("Methodologies rely on Transformer-based reinforcement learning.")
      ).toBeInTheDocument();
    });
  });

  test("displays error alert when message sending fails", async () => {
    fetchChatHistory.mockResolvedValueOnce({ data: [] });
    sendChatMessage.mockRejectedValueOnce(new Error("Network failed"));

    render(<ResearchChat searchId="test-search-123" paperCount={1} />);

    await waitFor(() => {
      expect(screen.getByText(/Suggested Deep-Dive Questions/i)).toBeInTheDocument();
    });

    const input = screen.getByPlaceholderText(/Ask a question about these papers/i);
    const sendButton = screen.getByRole("button", { name: /send message/i });

    fireEvent.change(input, { target: { value: "Tell me about this paper" } });
    fireEvent.click(sendButton);

    await waitFor(() => {
      expect(
        screen.getByText(/Failed to get an answer from the research assistant/i)
      ).toBeInTheDocument();
    });
  });
});
