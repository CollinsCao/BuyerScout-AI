"""Typed provider failures. Retry policy reads the code and status."""

from __future__ import annotations


class ProviderError(Exception):
    """A provider call or a safety check failed before a usable result was accepted."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_upstream",
        retryable: bool = False,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.fallback_allowed = True
