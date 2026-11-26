import React from "react";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom";
import LandingPage from "./LandingPage";

const mockUseAuth = jest.fn();

jest.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

describe("LandingPage Component", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("renders researcher-focused hero and guest actions when logged out", () => {
    mockUseAuth.mockReturnValue({ isAuthenticated: false });

    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByRole("heading", { level: 1, name: /stop skimming endless papers/i })
    ).toBeInTheDocument();

    const startLink = screen.getByRole("link", { name: /start researching/i });
    expect(startLink).toHaveAttribute("href", "/workspace");

    expect(screen.getAllByRole("link", { name: /sign in/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("link", { name: /sign up/i })).toHaveAttribute("href", "/register");
    expect(screen.getByText(/free instant search with no sign-up required/i)).toBeInTheDocument();
  });

  test("renders all four academic workflow cards cleanly without engineering jargon", () => {
    mockUseAuth.mockReturnValue({ isAuthenticated: false });

    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByRole("heading", { level: 2, name: /designed for faster literature reviews/i })
    ).toBeInTheDocument();

    [
      "Ask in Plain English",
      "Structured Paper Summaries",
      "Cross-Paper Synthesis",
      "PDF Briefs & Saved Library",
    ].forEach((title) => {
      expect(screen.getByRole("heading", { level: 3, name: title })).toBeInTheDocument();
    });

    expect(screen.queryByText(/async semaphores/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/taxonomy query planner/i)).not.toBeInTheDocument();

    expect(
      screen.getByRole("link", { name: /Mixture of Experts in LLMs/i })
    ).toHaveAttribute("href", "/workspace?q=Mixture%20of%20Experts%20in%20LLMs");
  });

  test("renders workspace and settings navigation when authenticated", () => {
    mockUseAuth.mockReturnValue({ isAuthenticated: true });

    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: /open workspace/i })).toHaveAttribute("href", "/workspace");
    expect(screen.getByRole("link", { name: /settings/i })).toHaveAttribute("href", "/settings");
    expect(screen.queryByRole("link", { name: /sign up/i })).not.toBeInTheDocument();
  });
});
