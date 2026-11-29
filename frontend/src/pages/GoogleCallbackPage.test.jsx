import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import "@testing-library/jest-dom";
import GoogleCallbackPage from "./GoogleCallbackPage";

const mockLoginWithGoogle = jest.fn();
const mockNavigate = jest.fn();

jest.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    loginWithGoogle: mockLoginWithGoogle,
    googleRedirectUri: "http://localhost:3000/auth/google/callback",
  }),
}));

jest.mock("react-router-dom", () => ({
  ...jest.requireActual("react-router-dom"),
  useNavigate: () => mockNavigate,
}));

describe("GoogleCallbackPage Component", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  test("exchanges single-use authorization code only once under React StrictMode", async () => {
    mockLoginWithGoogle.mockResolvedValueOnce({ user: { id: 1 } });

    render(
      <React.StrictMode>
        <MemoryRouter initialEntries={["/auth/google/callback?code=single-use-code-123"]}>
          <GoogleCallbackPage />
        </MemoryRouter>
      </React.StrictMode>
    );

    await waitFor(() => {
      expect(mockLoginWithGoogle).toHaveBeenCalledTimes(1);
    });
    expect(mockLoginWithGoogle).toHaveBeenCalledWith({
      code: "single-use-code-123",
      redirect_uri: "http://localhost:3000/auth/google/callback",
    });
    expect(mockNavigate).toHaveBeenCalledWith("/workspace", { replace: true });
  });

  test("renders error alert when OAuth error query param is present", async () => {
    render(
      <MemoryRouter initialEntries={["/auth/google/callback?error=access_denied"]}>
        <GoogleCallbackPage />
      </MemoryRouter>
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(/access_denied/i);
    expect(mockLoginWithGoogle).not.toHaveBeenCalled();
  });
});
