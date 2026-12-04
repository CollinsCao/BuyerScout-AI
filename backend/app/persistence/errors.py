"""Persistence failures that are not HTTP responses."""

from __future__ import annotations


class PersistenceError(Exception):
    """A record violates the documented data model."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
