"""Errors for product intelligence and ICP generation."""

from __future__ import annotations


class TargetingError(Exception):
    """A product-intelligence request cannot be completed."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        status_code: int = 400,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.status_code = status_code
