import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom";
import ResetPasswordPage from "./ResetPasswordPage";

const mockResetPassword = jest.fn();
const mockTokenClear = jest.fn();

jest.mock("../services/api", () => ({
  resetPassword: (...args) => mockResetPassword(...args),
  tokenStorage: {
    clear: (...args) => mockTokenClear(...args),
  },
}));

describe("ResetPasswordPage Component", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("shows error when no reset token is present in URL", () => {
    render(
      <MemoryRouter initialEntries={["/reset-password"]}>
        <ResetPasswordPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("alert")).toHaveTextContent(/no reset token found/i);
  });

  test("validates minimum password length and password match", async () => {
    render(
      <MemoryRouter initialEntries={["/reset-password?token=valid.reset.jwt"]}>
        <ResetPasswordPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: "short" },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: "short" },
    });
    fireEvent.click(screen.getByRole("button", { name: /reset password/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 8 characters/i);

    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: "LongEnough123!" },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: "DifferentPass123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: /reset password/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/i);
  });

  test("rejects whitespace-only password without calling API", async () => {
    render(
      <MemoryRouter initialEntries={["/reset-password?token=valid.reset.jwt"]}>
        <ResetPasswordPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText(/^new password$/i), {
      target: { value: "        " },
    });
    fireEvent.change(screen.getByLabelText(/confirm new password/i), {
      target: { value: "        " },
    });
    fireEvent.click(screen.getByRole("button", { name: /reset password/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/blank or whitespace/i);
    expect(mockResetPassword).not.toHaveBeenCalled();
  });

  test("clears stale auth session and shows Sign in now link on successful reset", async () => {
    mockResetPassword.mockResolvedValueOnce({ message: "Password reset" });
    const unauthorizedHandler = jest.fn();
    window.addEventListener("auth:unauthorized", unauthorizedHandler);

    try {
      render(
        <MemoryRouter initialEntries={["/reset-password?token=valid.reset.jwt"]}>
          <ResetPasswordPage />
        </MemoryRouter>
      );

      fireEvent.change(screen.getByLabelText(/^new password$/i), {
        target: { value: "BrandNew2026!" },
      });
      fireEvent.change(screen.getByLabelText(/confirm new password/i), {
        target: { value: "BrandNew2026!" },
      });
      fireEvent.click(screen.getByRole("button", { name: /reset password/i }));

      expect(await screen.findByText(/password reset successfully!/i)).toBeInTheDocument();
      await waitFor(() => {
        expect(mockResetPassword).toHaveBeenCalledWith("valid.reset.jwt", "BrandNew2026!");
        expect(mockTokenClear).toHaveBeenCalledTimes(1);
        expect(unauthorizedHandler).toHaveBeenCalledTimes(1);
      });

      const signInLink = screen.getByRole("link", { name: /sign in now/i });
      expect(signInLink).toHaveAttribute("href", "/login");
    } finally {
      window.removeEventListener("auth:unauthorized", unauthorizedHandler);
    }
  });
});
