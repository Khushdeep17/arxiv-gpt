import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";

jest.mock("../services/api", () => ({
  fetchAdminStats: jest.fn(),
  formatApiError: (err, fallback) => err?.response?.data?.detail || fallback,
}));

import { fetchAdminStats } from "../services/api";
import AdminDashboardModal from "./AdminDashboardModal";

describe("AdminDashboardModal Component", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("renders nothing when closed", () => {
    const { container } = render(
      <AdminDashboardModal isOpen={false} onClose={jest.fn()} />
    );
    expect(container.firstChild).toBeNull();
  });

  test("fetches and displays system metrics when opened", async () => {
    fetchAdminStats.mockResolvedValueOnce({
      data: {
        total_users: 42,
        users_by_role: { admin: 2, user: 40 },
        total_searches: 150,
        total_saved_papers: 88,
        redis_connected: true,
        redis_status: "connected",
        redis_info: {
          keyspace_hits: 300,
          keyspace_misses: 100,
          hit_rate_percent: 75,
          used_memory_human: "2.40M",
        },
        cache_metrics: {
          backend: "redis",
          hits: 300,
          misses: 100,
          hit_rate_percent: 75,
        },
      },
    });

    render(<AdminDashboardModal isOpen={true} onClose={jest.fn()} />);

    await waitFor(() => {
      expect(screen.getByText("42")).toBeInTheDocument();
    });

    expect(screen.getByText("150")).toBeInTheDocument();
    expect(screen.getByText("88")).toBeInTheDocument();
    expect(screen.getByText(/redis connected/i)).toBeInTheDocument();
    expect(screen.getByText("75%")).toBeInTheDocument();
    expect(screen.getByText("2.40M")).toBeInTheDocument();
  });

  test("displays error alert when stats request fails", async () => {
    fetchAdminStats.mockRejectedValueOnce({
      response: { status: 403, data: { detail: "Admin privileges required." } },
    });

    render(<AdminDashboardModal isOpen={true} onClose={jest.fn()} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /admin privileges required/i
    );
  });
});
