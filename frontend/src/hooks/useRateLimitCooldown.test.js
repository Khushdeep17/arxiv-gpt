import { renderHook, act } from "@testing-library/react";
import { useRateLimitCooldown } from "./useRateLimitCooldown";

describe("useRateLimitCooldown", () => {
  beforeEach(() => {
    jest.useFakeTimers();
    localStorage.clear();
  });

  afterEach(() => {
    jest.useRealTimers();
    localStorage.clear();
  });

  test("initializes with 0 seconds and isRateLimited false", () => {
    const { result } = renderHook(() => useRateLimitCooldown());
    expect(result.current.secondsLeft).toBe(0);
    expect(result.current.isRateLimited).toBe(false);
  });

  test("handles 429 error and activates cooldown with countdown", () => {
    const { result } = renderHook(() => useRateLimitCooldown());

    const fake429 = {
      response: {
        status: 429,
        headers: { "retry-after": "5" },
      },
    };

    act(() => {
      const handled = result.current.handleRateLimitError(fake429);
      expect(handled).toBe(true);
    });

    expect(result.current.secondsLeft).toBe(5);
    expect(result.current.isRateLimited).toBe(true);

    // Advance 2 seconds
    act(() => {
      jest.advanceTimersByTime(2000);
    });

    expect(result.current.secondsLeft).toBe(3);
    expect(result.current.isRateLimited).toBe(true);

    // Advance 3 more seconds to completion
    act(() => {
      jest.advanceTimersByTime(3000);
    });

    expect(result.current.secondsLeft).toBe(0);
    expect(result.current.isRateLimited).toBe(false);
  });

  test("ignores non-429 errors and returns false", () => {
    const { result } = renderHook(() => useRateLimitCooldown());

    const fake500 = {
      response: {
        status: 500,
      },
    };

    act(() => {
      const handled = result.current.handleRateLimitError(fake500);
      expect(handled).toBe(false);
    });

    expect(result.current.secondsLeft).toBe(0);
    expect(result.current.isRateLimited).toBe(false);
  });

  test("resumes remaining timer from localStorage on mount", () => {
    const futureUnlock = Date.now() + 10000; // 10 seconds in future
    localStorage.setItem("arxiv_rate_limit_unlock_at", String(futureUnlock));

    const { result } = renderHook(() => useRateLimitCooldown());

    expect(result.current.secondsLeft).toBeGreaterThanOrEqual(9);
    expect(result.current.isRateLimited).toBe(true);
  });
});
