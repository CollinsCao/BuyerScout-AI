"""LLM port and the deterministic offline provider."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ValidationError

from app.workflow.extraction import extract_company_facts, urls_in_text
from app.workflow.sources import supported_organization_names


class LlmMessage(BaseModel):
    """One message. User content is data, including the product description."""

    role: str
    content: str


class LlmUsage(BaseModel):
    """Token counts when a provider reports them. The fake provider may set them."""

    input_tokens: int | None = None
    output_tokens: int | None = None


class StructuredCompletion(BaseModel):
    """A schema-validated provider payload."""

    task: str
    payload: dict[str, object]
    usage: LlmUsage
    model: str | None = None


class LlmProviderError(Exception):
    """A provider failed before a usable payload was accepted."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_upstream",
        retryable: bool = True,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class LlmTimeoutError(LlmProviderError):
    """The provider did not answer inside the requested timeout."""

    def __init__(self, message: str = "LLM provider timed out") -> None:
        super().__init__(message, code="provider_timeout", retryable=True)


class LlmResponseError(LlmProviderError):
    """The provider response did not match the task schema."""

    def __init__(
        self,
        message: str = "LLM provider returned an invalid schema",
        *,
        usage: LlmUsage | None = None,
    ) -> None:
        super().__init__(message, code="llm_schema_invalid", retryable=False)
        self.usage = usage


@dataclass
class LlmCall:
    """A recorded offline call. Tests use it to inspect prompt boundaries."""

    task: str
    timeout: float
    messages: list[LlmMessage]


class LlmProvider(Protocol):
    """Structured completion port. Live adapters are out of scope."""

    async def complete_structured(
        self,
        task: str,
        schema: type[BaseModel],
        messages: list[LlmMessage],
        timeout: float,
    ) -> StructuredCompletion:
        """Return a payload that validates against schema."""


@dataclass
class FakeLlmProvider:
    """Deterministic provider for tests and offline development.

    Output from this provider is fixture behavior. It is not a live model analysis.
    """

    payloads: dict[str, object] | None = None
    usage: LlmUsage = field(default_factory=LlmUsage)
    timeout_tasks: set[str] = field(default_factory=set)
    error_tasks: dict[str, str] = field(default_factory=dict)
    malformed_tasks: dict[str, int] = field(default_factory=dict)
    calls: list[LlmCall] = field(default_factory=list)

    async def complete_structured(
        self,
        task: str,
        schema: type[BaseModel],
        messages: list[LlmMessage],
        timeout: float,
    ) -> StructuredCompletion:
        self.calls.append(LlmCall(task=task, timeout=timeout, messages=list(messages)))
        if timeout <= 0:
            message = "timeout must be greater than zero"
            raise LlmProviderError(message)
        if task in self.timeout_tasks:
            raise LlmTimeoutError()
        if task in self.error_tasks:
            raise LlmProviderError(self.error_tasks[task])
        remaining = self.malformed_tasks.get(task, 0)
        if remaining > 0:
            self.malformed_tasks[task] = remaining - 1
            raise LlmResponseError("malformed provider payload")
        payload = _payload_for(task, messages, self.payloads)
        try:
            validated = schema.model_validate(payload)
        except ValidationError as exc:
            raise LlmResponseError("malformed provider payload") from exc
        dumped = validated.model_dump(mode="json")
        return StructuredCompletion(
            task=task,
            payload=dumped,
            usage=self.usage,
            model=None,
        )


def _payload_for(
    task: str,
    messages: list[LlmMessage],
    payloads: dict[str, object] | None,
) -> object:
    if payloads is not None:
        if task not in payloads:
            message = f"no fake payload for {task}"
            raise LlmProviderError(message, retryable=False)
        return payloads[task]
    return _offline_payload(task, messages)


def _offline_payload(task: str, messages: list[LlmMessage]) -> dict[str, object]:
    """Build a schema-valid payload without adding facts absent from the description."""
    data = _user_data(messages)
    description = _text(data.get("product_description")).casefold()
    categories = _categories(data.get("allowed_categories"))
    matched = [
        category
        for category in categories
        if any(term.casefold() in description for term in category["terms"] if term)
    ]
    category_id = matched[0]["id"] if len(matched) == 1 else None
    if task == "interpret_product":
        return {
            "category_id": category_id,
            "business_model": None,
            "attributes": [],
            "use_cases": [],
            "assumptions": [],
            "uncertainties": [
                "No structured product specification was provided.",
            ],
        }
    if task == "build_icp":
        terms = matched[0]["terms"] if len(matched) == 1 else []
        return {
            "buyer_categories": _strings(data.get("buyer_categories")),
            "characteristics": _strings(data.get("characteristics")),
            "keywords": [term for term in terms if term.casefold() in description],
            "exclusion_criteria": _strings(data.get("exclusions")),
            "assumptions": [],
            "uncertainties": [],
        }
    if task == "plan_queries":
        return {"queries": []}
    document = _text(data.get("document"))
    if task == "extract_candidates":
        return {
            "urls": urls_in_text(document),
            "organization_names": supported_organization_names(document),
        }
    if task == "extract_company":
        return extract_company_facts(document).model_dump()
    message = f"unsupported task {task}"
    raise LlmProviderError(message, retryable=False)


def _user_data(messages: list[LlmMessage]) -> dict[str, object]:
    for message in reversed(messages):
        if message.role != "user":
            continue
        try:
            loaded: object = json.loads(message.content)
        except json.JSONDecodeError:
            return {}
        if isinstance(loaded, dict):
            return {str(key): value for key, value in loaded.items()}
    return {}


def _categories(value: object) -> list[dict[str, list[str] | str]]:
    if not isinstance(value, list):
        return []
    categories: list[dict[str, list[str] | str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        identifier = item.get("id")
        terms = item.get("terms")
        if not isinstance(identifier, str) or not isinstance(terms, list):
            continue
        categories.append(
            {
                "id": identifier,
                "terms": [term for term in terms if isinstance(term, str)],
            }
        )
    return categories


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _text(value: object) -> str:
    if isinstance(value, str):
        return value
    return ""
