import { useState, useEffect, useCallback } from "react";
import { getRetryAfterSeconds } from "../services/errorHandler";

const STORAGE_KEY = "arxiv_rate_limit_unlock_at";

export function useRateLimitCooldown() {
  const [secondsLeft, setSecondsLeft] = useState(() => {
    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      if (stored) {
        const unlockAt = parseInt(stored, 10);
        const remaining = Math.ceil((unlockAt - Date.now()) / 1000);
        if (remaining > 0) return remaining;
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      // Graceful fallback if localStorage is disabled or restricted
    }
    return 0;
  });

  // Decrement timer every second until reaching zero
  useEffect(() => {
    if (secondsLeft <= 0) {
      try {
        localStorage.removeItem(STORAGE_KEY);
      } catch {}
      return;
    }

    const timer = setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          try {
            localStorage.removeItem(STORAGE_KEY);
          } catch {}
          return 0;
        }
        return prev - 1;
      });
    }, 1000);

    return () => clearInterval(timer);
  }, [secondsLeft]);

  // Invoked inside API catch blocks to trigger cooldown
  const handleRateLimitError = useCallback((err) => {
    if (err?.response?.status === 429) {
      const waitSeconds = getRetryAfterSeconds(err) || 15;
      try {
        localStorage.setItem(STORAGE_KEY, String(Date.now() + waitSeconds * 1000));
      } catch {}
      setSecondsLeft(waitSeconds);
      return true;
    }
    return false;
  }, []);

  const resetCooldown = useCallback(() => {
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {}
    setSecondsLeft(0);
  }, []);

  return {
    secondsLeft,
    isRateLimited: secondsLeft > 0,
    handleRateLimitError,
    resetCooldown,
  };
}
