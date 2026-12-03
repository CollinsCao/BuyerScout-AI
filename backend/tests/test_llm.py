"""Fake LLM provider contracts. No live provider is called."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ConfigDict

from app.providers.llm import (
    FakeLlmProvider,
    LlmMessage,
    LlmProviderError,
    LlmResponseError,
    LlmTimeoutError,
    LlmUsage,
)


class _Echo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str


def _messages() -> list[LlmMessage]:
    return [
        LlmMessage(role="system", content="Return JSON only."),
        LlmMessage(role="user", content='{"product_description": "Residential dishwashers."}'),
    ]


@pytest.mark.asyncio
async def test_fake_provider_validates_payload_and_reports_usage() -> None:
    provider = FakeLlmProvider(
        payloads={"interpret_product": {"value": "kept"}},
        usage=LlmUsage(input_tokens=3, output_tokens=4),
    )

    completed = await provider.complete_structured(
        "interpret_product",
        _Echo,
        _messages(),
        5,
    )

    assert completed.payload == {"value": "kept"}
    assert completed.usage.input_tokens == 3
    assert completed.usage.output_tokens == 4
    assert provider.calls[0].timeout == 5
    assert provider.calls[0].messages[0].role == "system"


@pytest.mark.asyncio
async def test_fake_provider_rejects_malformed_payloads() -> None:
    provider = FakeLlmProvider(payloads={"interpret_product": {"value": 1}})

    with pytest.raises(LlmResponseError):
        await provider.complete_structured("interpret_product", _Echo, _messages(), 5)


@pytest.mark.asyncio
async def test_fake_provider_timeout_and_upstream_errors() -> None:
    timeout_provider = FakeLlmProvider(timeout_tasks={"interpret_product"})
    with pytest.raises(LlmTimeoutError) as timeout:
        await timeout_provider.complete_structured("interpret_product", _Echo, _messages(), 5)
    assert timeout.value.code == "provider_timeout"
    assert timeout.value.retryable is True

    failed = FakeLlmProvider(error_tasks={"interpret_product": "upstream unavailable"})
    with pytest.raises(LlmProviderError) as upstream:
        await failed.complete_structured("interpret_product", _Echo, _messages(), 5)
    assert upstream.value.code == "provider_upstream"
    assert upstream.value.retryable is True


@pytest.mark.asyncio
async def test_fake_provider_rejects_a_non_positive_timeout() -> None:
    provider = FakeLlmProvider(payloads={"interpret_product": {"value": "kept"}})

    with pytest.raises(LlmProviderError):
        await provider.complete_structured("interpret_product", _Echo, _messages(), 0)
