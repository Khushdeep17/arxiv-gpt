import { formatApiError, getRetryAfterSeconds } from "./errorHandler";

describe("formatApiError", () => {
  test("handles undefined response as network error", () => {
    const error = new Error("Network Error");
    const result = formatApiError(error);
    expect(result).toBe(
      "Backend connection failed. Unable to reach the server. Please verify the backend is running."
    );
  });

  test("handles timeout error specifically", () => {
    const error = { code: "ECONNABORTED", message: "timeout of 5000ms exceeded" };
    const result = formatApiError(error);
    expect(result).toBe("Request timed out. The backend server took too long to respond.");
  });

  test("handles 401 with string detail", () => {
    const error = {
      response: {
        status: 401,
        data: { detail: "Invalid email or password" },
      },
    };
    expect(formatApiError(error)).toBe("Invalid email or password");
  });

  test("handles 401 with default message when detail is missing", () => {
    const error = {
      response: {
        status: 401,
        data: {},
      },
    };
    expect(formatApiError(error)).toBe(
      "Your session has expired or you are unauthorized. Please sign in again."
    );
  });

  test("handles 403 forbidden", () => {
    const error = {
      response: {
        status: 403,
        data: { detail: "Access forbidden. User not permitted." },
      },
    };
    expect(formatApiError(error)).toBe("Access forbidden. User not permitted.");
  });

  test("handles 422 with FastAPI validation array", () => {
    const error = {
      response: {
        status: 422,
        data: {
          detail: [
            { loc: ["body", "query"], msg: "Query too short", type: "value_error" },
            { loc: ["body", "max_results"], msg: "Must be greater than 0", type: "value_error" },
          ],
        },
      },
    };
    expect(formatApiError(error)).toBe(
      "Validation error: Query too short, Must be greater than 0"
    );
  });

  test("handles 422 with string detail", () => {
    const error = {
      response: {
        status: 422,
        data: { detail: "Query length must be at least 3 characters" },
      },
    };
    expect(formatApiError(error)).toBe("Query length must be at least 3 characters");
  });

  test("handles 500 internal server error cleanly", () => {
    const error = {
      response: {
        status: 500,
        data: { detail: "Database connection failed secretly" },
      },
    };
    expect(formatApiError(error)).toBe(
      "The backend server encountered an error processing your request. Please try again later."
    );
  });

  test("handles 400 Bad Request with detail", () => {
    const error = {
      response: {
        status: 400,
        data: { detail: "Query too short" },
      },
    };
    expect(formatApiError(error)).toBe("Query too short");
  });

  test("handles 429 rate limit with string detail", () => {
    const error = {
      response: {
        status: 429,
        data: { detail: "Too many AI requests. Please wait 15s before trying again." },
        headers: { "retry-after": "15" },
      },
    };
    expect(formatApiError(error)).toBe("Too many AI requests. Please wait 15s before trying again.");
  });

  test("handles 429 rate limit without detail but with retry-after header", () => {
    const error = {
      response: {
        status: 429,
        data: {},
        headers: { "retry-after": "18" },
      },
    };
    expect(formatApiError(error)).toBe("Too many requests. Please wait 18s before trying again.");
    expect(getRetryAfterSeconds(error)).toBe(18);
  });

  test("getRetryAfterSeconds returns null when header is absent or invalid", () => {
    expect(getRetryAfterSeconds(null)).toBeNull();
    expect(getRetryAfterSeconds({})).toBeNull();
    expect(getRetryAfterSeconds({ response: { headers: {} } })).toBeNull();
    expect(getRetryAfterSeconds({ response: { headers: { "retry-after": "invalid" } } })).toBeNull();
  });

  test("surfaces upstream gateway detail for 502-504 errors", () => {
    const error = {
      response: {
        status: 502,
        data: { detail: "Could not download or extract text from this arXiv PDF right now." },
      },
    };
    expect(formatApiError(error)).toBe(
      "Could not download or extract text from this arXiv PDF right now."
    );
  });

  test("uses fallback message when no specific detail is available", () => {
    const error = {
      response: {
        status: 418,
        data: null,
      },
    };
    expect(formatApiError(error, "Custom fallback")).toBe("Custom fallback");
  });
});

