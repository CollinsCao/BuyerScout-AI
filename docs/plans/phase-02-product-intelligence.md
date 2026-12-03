# Phase 2 — Product intelligence and ICP generation

Status: Implemented on 2026-12-02. Awaiting review. Do not start company discovery.
Last updated: 2026-12-02.

Decision record: [../adr/003-home-appliances-and-phase-2.md](../adr/003-home-appliances-and-phase-2.md).

## Goal

Turn an unstructured product description and structured targeting preferences into a validated product profile, ideal customer profile, and search plan. Use the home appliances pack and a fake LLM. Do not discover companies.

## In scope

- Typed contracts for product input, product profile, targeting preferences, the industry pack, the ICP, search queries, and the search plan.
- `config/industries/home_appliances.yaml`, validated at load time.
- An LLM port and a deterministic fake provider. No Anthropic adapter and no API key.
- Deterministic checks for roles, geography, duplicates, query budget, exclusions, and unsupported model text.
- `POST /api/v1/product-intelligence`, labeled `analysis_source: fake_provider`.
- Offline evaluation cases. They are fixture checks, not a live-model quality score.

## Out of scope

Live LLM adapters, Tavily, Firecrawl, SAM.gov, crawling, company discovery, ranking, buying-signal detection, the frontend, Redis, Celery, pgvector, and AWS.

## Acceptance criteria

1. A valid description and U.S. geography produce a profile, an ICP, and at least one buyer-discovery query through the fake provider.
2. Invalid or oversized input returns `validation_error` and does not call the provider.
3. The pack loader rejects a missing role list, a duplicate role id, an unknown field, and a non-mapping document.
4. `home_appliances` defines the role ids and buyer-compatibility flags in ADR 003. Core modules do not branch on that id.
5. User geography and buyer roles are preserved when the fake provider returns conflicting values.
6. Search queries are deduplicated, capped at 12, and split into `buyer_discovery` and `competitor_research`.
7. Specifications absent from the description are not stored. Missing and unknown values stay explicit.
8. `/health` and `/ready` keep the Phase 1 response documents.
9. Offline tests and CI do not call a paid API and do not require provider credentials.

## Verification

From `backend/` on 2026-12-02, Python 3.12.16 and uv 0.13.10, with the non-dot virtualenv from the Phase 1 macOS note:

| Command | Result |
| --- | --- |
| `uv sync --locked` | Installed the locked environment, including PyYAML |
| `uv run pytest` | 50 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | No issues in 16 source files |
| `git diff --check` | No whitespace errors |

The offline evaluation file `backend/tests/evaluation/home_appliances_cases.py` has 12 hand-authored cases. `tests/evaluation/test_offline_cases.py` runs them with `FakeLlmProvider`. That run is included in the 50 passed tests. It is not a precision, recall, or live-model accuracy result.

A process started from `/tmp` kept the Phase 1 health and readiness responses and returned `analysis_source: fake_provider` from `POST /api/v1/product-intelligence`.
