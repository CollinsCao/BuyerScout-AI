"""Request limits copied from the architecture budget table."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

_CONTENT_TYPES = frozenset({"text/html", "text/plain", "application/xhtml+xml"})
_CEILINGS: dict[str, float] = {
    "connect_timeout_seconds": 5,
    "read_timeout_seconds": 20,
    "max_response_bytes": 1_000_000,
    "max_redirects": 3,
    "max_attempts": 3,
    "max_results_per_query": 5,
    "max_url_length": 2048,
    "llm_timeout_seconds": 60,
    "max_retry_after_seconds": 30,
}


class RequestPolicy(BaseModel):
    """Per-call limits. Values may be lowered and cannot exceed the ceilings."""

    model_config = ConfigDict(extra="forbid")

    connect_timeout_seconds: float = 5
    read_timeout_seconds: float = 20
    max_response_bytes: int = 1_000_000
    max_redirects: int = 3
    max_attempts: int = 3
    max_results_per_query: int = 5
    max_url_length: int = 2048
    allowed_content_types: tuple[str, ...] = ("text/html", "text/plain", "application/xhtml+xml")
    llm_timeout_seconds: float = 60
    max_retry_after_seconds: float = 30

    @model_validator(mode="after")
    def within_ceilings(self) -> RequestPolicy:
        for name, ceiling in _CEILINGS.items():
            value = float(getattr(self, name))
            if value <= 0 or value > ceiling:
                message = f"{name} must be greater than zero and at most {ceiling}"
                raise ValueError(message)
        allowed = set(self.allowed_content_types)
        if not allowed or not allowed <= _CONTENT_TYPES:
            message = "allowed content types cannot be widened"
            raise ValueError(message)
        return self


def media_type_allowed(value: str | None, allowed: tuple[str, ...]) -> bool:
    """Accept a media type and ignore parameters such as charset."""
    if value is None or value.strip() == "":
        return False
    media = value.split(";", 1)[0].strip().lower()
    return media in allowed


def content_exceeds(content: str, max_bytes: int) -> bool:
    """Compare the UTF-8 body length with the configured cap."""
    return len(content.encode("utf-8")) > max_bytes
