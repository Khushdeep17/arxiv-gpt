"""Shared classification and observability helpers for Groq LLM errors."""

import logging

import httpx
from groq import APIConnectionError, APITimeoutError, AuthenticationError, GroqError, PermissionDeniedError


def is_groq_auth_error(exc: Exception) -> bool:
    """Return True when an exception indicates a missing, invalid, or revoked GROQ_API_KEY (HTTP 401)."""
    if isinstance(exc, AuthenticationError):
        return True
    if getattr(exc, "status_code", None) == 401:
        return True
    msg = str(exc).lower()
    if isinstance(exc, GroqError) and ("api_key" in msg or "invalid api key" in msg):
        return True
    if "invalid_api_key" in msg:
        return True
    return False


def is_groq_permission_error(exc: Exception) -> bool:
    """Return True when Groq rejects the caller with HTTP 403 PermissionDenied."""
    return isinstance(exc, PermissionDeniedError) or getattr(exc, "status_code", None) == 403


def is_groq_network_error(exc: Exception) -> bool:
    """Return True for transient network, DNS, socket, or timeout failures."""
    return isinstance(
        exc,
        (
            APIConnectionError,
            APITimeoutError,
            httpx.HTTPError,
            ConnectionError,
            TimeoutError,
            OSError,
        ),
    )


def log_groq_failure(
    service_logger: logging.Logger,
    operation: str,
    exc: Exception,
    fallback_action: str,
    *,
    final: bool = True,
) -> None:
    """Log Groq failures with explicit separation between 401 auth errors and transient/network issues."""
    exc_type = type(exc).__name__
    if is_groq_auth_error(exc):
        service_logger.error(
            "GROQ AUTH ERROR (401) in %s: GROQ_API_KEY is missing, invalid, or revoked (%s). %s",
            operation,
            exc_type,
            fallback_action,
        )
        return

    if is_groq_permission_error(exc):
        service_logger.error(
            "GROQ PERMISSION ERROR (403) in %s: access denied by Groq (%s). %s",
            operation,
            exc_type,
            fallback_action,
        )
        return

    log_fn = service_logger.error if final else service_logger.warning
    if is_groq_network_error(exc):
        log_fn(
            "Groq transient network/timeout error in %s (%s: %s). %s",
            operation,
            exc_type,
            exc,
            fallback_action,
        )
        return

    log_fn(
        "Groq LLM call failed in %s (%s: %s). %s",
        operation,
        exc_type,
        exc,
        fallback_action,
    )
