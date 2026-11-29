import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom";

const mockUpdateUserData = jest.fn();
const mockUseAuth = jest.fn();

jest.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

jest.mock("../services/api", () => ({
  tokenStorage: {
    get: jest.fn(() => "tok"),
    set: jest.fn(),
    clear: jest.fn(),
  },
  fetchCurrentUser: jest.fn(),
  updateProfile: jest.fn(),
  setPassword: jest.fn(),
  changePassword: jest.fn(),
  deleteAccount: jest.fn(),
  formatApiError: (err, fallback) => err?.response?.data?.detail || fallback,
}));

import {
  fetchCurrentUser,
  updateProfile,
  setPassword,
  tokenStorage,
} from "../services/api";
import SettingsPage from "./SettingsPage";

describe("SettingsPage Component", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("renders avatar URL input and saves profile picture update", async () => {
    const googleUser = {
      id: "u-1",
      email: "student@gmail.com",
      full_name: "Student Dev",
      avatar_url: "",
      auth_provider: "google",
      has_password: false,
      role: "user",
    };

    mockUseAuth.mockReturnValue({
      user: googleUser,
      isAuthenticated: true,
      loading: false,
      logout: jest.fn(),
      updateUserData: mockUpdateUserData,
    });
    fetchCurrentUser.mockResolvedValueOnce({ data: googleUser });
    updateProfile.mockResolvedValueOnce({
      data: {
        ...googleUser,
        full_name: "Student Updated",
        avatar_url: "https://example.com/pfp.png",
      },
    });

    render(
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    );

    const avatarInput = screen.getByLabelText(/profile picture url/i);
    fireEvent.change(avatarInput, {
      target: { value: "https://example.com/pfp.png" },
    });
    fireEvent.change(screen.getByLabelText(/full name/i), {
      target: { value: "Student Updated" },
    });

    fireEvent.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => {
      expect(updateProfile).toHaveBeenCalledWith({
        full_name: "Student Updated",
        avatar_url: "https://example.com/pfp.png",
      });
    });
    expect(await screen.findByText(/profile updated successfully/i)).toBeInTheDocument();
  });

  test("allows Google OAuth user without password to set a local password", async () => {
    const googleUser = {
      id: "u-2",
      email: "oauth@gmail.com",
      full_name: "OAuth User",
      auth_provider: "google",
      has_password: false,
      role: "user",
    };

    mockUseAuth.mockReturnValue({
      user: googleUser,
      isAuthenticated: true,
      loading: false,
      logout: jest.fn(),
      updateUserData: mockUpdateUserData,
    });
    fetchCurrentUser.mockResolvedValueOnce({ data: googleUser });
    setPassword.mockResolvedValueOnce({
      data: {
        access_token: "fresh-jwt-token",
        token_type: "bearer",
        user: { ...googleUser, has_password: true },
      },
    });

    render(
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { name: /set local password/i })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: "MyNewPass123!" },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: "MyNewPass123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^set password$/i }));

    await waitFor(() => {
      expect(setPassword).toHaveBeenCalledWith({ new_password: "MyNewPass123!" });
      expect(tokenStorage.set).toHaveBeenCalledWith("fresh-jwt-token");
    });
    expect(await screen.findByText(/local password set/i)).toBeInTheDocument();
  });
});
