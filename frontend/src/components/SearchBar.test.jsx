import React from "react";
import { render, screen, fireEvent } from "@testing-library/react";
import "@testing-library/jest-dom";
import SearchBar from "./SearchBar";

describe("SearchBar Component", () => {
  const defaultProps = {
    query: "attention mechanism",
    setQuery: jest.fn(),
    onSearch: jest.fn(),
    loading: false,
    disabled: false,
    disabledText: "",
  };

  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("renders search input, time filter pills, and submit button without redundant sort dropdown", () => {
    render(<SearchBar {...defaultProps} />);

    expect(screen.getByLabelText(/Research Topic or Question/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Max results/i)).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /Date range filter/i })).toBeInTheDocument();
    expect(screen.queryByLabelText(/Sort criterion/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "All Time" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "30d" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "6m" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1y" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "3y" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /Analysis depth/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Search & Summarize Papers/i })).toBeInTheDocument();
  });

  test("submits with selected time filter pill and defaults to relevance sort", () => {
    const handleSearch = jest.fn();
    render(<SearchBar {...defaultProps} onSearch={handleSearch} />);

    // Select 30d pill
    const pill30d = screen.getByRole("button", { name: "30d" });
    fireEvent.click(pill30d);
    expect(pill30d).toHaveAttribute("aria-pressed", "true");

    // Switch to 6m pill
    const pill6m = screen.getByRole("button", { name: "6m" });
    fireEvent.click(pill6m);
    expect(pill6m).toHaveAttribute("aria-pressed", "true");
    expect(pill30d).toHaveAttribute("aria-pressed", "false");

    // Submit form
    const submitBtn = screen.getByRole("button", { name: /Search & Summarize Papers/i });
    fireEvent.click(submitBtn);

    expect(handleSearch).toHaveBeenCalledTimes(1);
    expect(handleSearch).toHaveBeenCalledWith({
      query: "attention mechanism",
      maxResults: 3,
      sortBy: "relevance",
      dateRange: "6m",
    });
  });

  test("shows validation error on empty or short query submit", () => {
    const handleSearch = jest.fn();
    render(<SearchBar {...defaultProps} query="hi" onSearch={handleSearch} />);

    const submitBtn = screen.getByRole("button", { name: /Search & Summarize Papers/i });
    fireEvent.click(submitBtn);

    expect(handleSearch).not.toHaveBeenCalled();
    expect(
      screen.getByText(/Search query must be at least 3 characters long/i)
    ).toBeInTheDocument();
  });

  test("renders clear button when query is non-empty and clears input", () => {
    const setQuery = jest.fn();
    render(<SearchBar {...defaultProps} query="neural networks" setQuery={setQuery} />);

    const clearBtn = screen.getByRole("button", { name: /Clear search query/i });
    fireEvent.click(clearBtn);
    expect(setQuery).toHaveBeenCalledWith("");
  });
});
