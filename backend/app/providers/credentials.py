"""Fail-closed live credential checks.

Required providers are Tavily search, direct page fetch, and Anthropic
extraction. Firecrawl and SAM.gov stay off unless the operator enables them.
A missing required value refuses live mode. It does not select fixture data.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings
from app.providers.errors import ProviderError

# Model ids listed on the Claude models overview on 2026-12-08.
# https://platform.claude.com/docs/en/models/overview
DOCUMENTED_ANTHROPIC_MODELS = frozenset(
    {
        "claude-fable-5-2",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
    }
)


@dataclass(frozen=True)
class LiveCredentials:
    """Secret values already checked for presence. Callers must not log them."""

    tavily_api_key: str
    anthropic_api_key: str
    anthropic_model: str
    firecrawl_api_key: str | None
    sam_gov_api_key: str | None


def require_live_credentials(settings: Settings) -> LiveCredentials:
    """Return live credentials or raise before any adapter is constructed."""
    if settings.demo_mode:
        message = "live mode and demo mode cannot be combined"
        raise ProviderError(message, code="live_providers_disabled")
    tavily = _required(settings.tavily_api_key, "BUYERSCOUT_TAVILY_API_KEY")
    anthropic = _required(settings.anthropic_api_key, "BUYERSCOUT_ANTHROPIC_API_KEY")
    model = settings.anthropic_model
    if model == "":
        message = "BUYERSCOUT_ANTHROPIC_MODEL is required when live mode is on"
        raise ProviderError(message, code="live_providers_disabled")
    if model not in DOCUMENTED_ANTHROPIC_MODELS:
        message = "BUYERSCOUT_ANTHROPIC_MODEL is not a documented model id"
        raise ProviderError(message, code="live_providers_disabled")
    firecrawl = _optional(
        settings.firecrawl_enabled,
        settings.firecrawl_api_key,
        "BUYERSCOUT_FIRECRAWL_API_KEY",
    )
    sam = _optional(
        settings.sam_gov_enabled,
        settings.sam_gov_api_key,
        "BUYERSCOUT_SAM_GOV_API_KEY",
    )
    return LiveCredentials(
        tavily_api_key=tavily,
        anthropic_api_key=anthropic,
        anthropic_model=model,
        firecrawl_api_key=firecrawl,
        sam_gov_api_key=sam,
    )


def _required(value: object, name: str) -> str:
    secret = _secret(value)
    if secret is None:
        message = f"{name} is required when live mode is on"
        raise ProviderError(message, code="live_providers_disabled")
    return secret


def _optional(enabled: bool, value: object, name: str) -> str | None:
    if not enabled:
        return None
    secret = _secret(value)
    if secret is None:
        message = f"{name} is required when that provider is enabled"
        raise ProviderError(message, code="live_providers_disabled")
    return secret


def _secret(value: object) -> str | None:
    if value is None:
        return None
    getter = getattr(value, "get_secret_value", None)
    if callable(getter):
        loaded = getter()
        if isinstance(loaded, str) and loaded.strip() != "":
            return loaded
        return None
    if isinstance(value, str) and value.strip() != "":
        return value
    return None
