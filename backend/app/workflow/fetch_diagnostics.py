"""Sanitized fetch-failure categories. Messages stay fixed and contain no secrets."""

from __future__ import annotations

from dataclasses import dataclass

from app.providers.errors import ProviderError


@dataclass(frozen=True)
class FetchDiagnostic:
    """One failed retrieval. The category is safe to store and display."""

    error_category: str
    http_status: int | None
    robots_outcome: str
    redirect_outcome: str
    retryable: bool


def diagnose_fetch_failure(exc: ProviderError) -> FetchDiagnostic:
    """Map a page-fetch error. Website denial is not a paid-provider auth failure."""
    message = exc.message.casefold()
    status = exc.status_code if isinstance(exc.status_code, int) else None
    if "robots.txt disallows" in message or "robots.txt refused" in message:
        return FetchDiagnostic("robots_denied", status, "denied", "none", False)
    if "robots.txt" in message:
        return FetchDiagnostic("robots_denied", status, "unreadable", "none", False)
    if "redirect" in message:
        return FetchDiagnostic("redirect_blocked", status, "not_checked", "blocked", False)
    if exc.code == "provider_timeout":
        return FetchDiagnostic("timeout", status, "not_checked", "none", True)
    if exc.code == "provider_auth":
        return FetchDiagnostic("website_access_denied", status, "not_checked", "none", False)
    if exc.code == "provider_rate_limited":
        return FetchDiagnostic("rate_limited", status, "not_checked", "none", exc.retryable)
    return FetchDiagnostic("fetch_blocked", status, "not_checked", "none", False)
