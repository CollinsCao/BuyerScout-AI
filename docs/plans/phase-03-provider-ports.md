# Phase 3 — Provider ports and safe fetch

Status: Implemented on 2026-12-03. Awaiting review. Do not start company discovery.
Last updated: 2026-12-03.

Roadmap: [../ROADMAP.md](../ROADMAP.md). This phase keeps the existing phase numbers. It does not add company discovery.

## Scope check

The roadmap names this phase "Provider ports and safe fetch." The implementation request describes the same work in more detail: typed ports, deterministic fakes, a fail-closed composition root, URL safety, request limits, the budget table already in [../ARCHITECTURE.md](../ARCHITECTURE.md), and provider logs.

No later phase is renumbered. Live Tavily, Firecrawl, SAM.gov, and Anthropic adapters stay in Phase 8. Persistence stays in Phase 4. Offline company research stays in Phase 5.

## Goal

Give the API typed search, fetch, and procurement ports with deterministic fakes, and enforce the URL, retry, and budget rules before any live adapter exists.

## In scope

- Typed requests and responses for search, fetch, and procurement. The Phase 2 `LlmProvider` stays the LLM port.
- Deterministic fake providers for offline tests. Their payloads use reserved `.example` hosts and `provider_mode: fake`.
- A composition root that builds fakes when live mode is off and refuses live adapters without opening a socket.
- A URL policy for schemes, credentials, IP literals, private and non-global addresses, metadata names, the denylist, and every redirect.
- Request limits from the architecture budget table, including timeouts, response size, redirects, content types, and attempt counts.
- A per-run budget ledger for search, fetch, procurement, and LLM calls. Retries consume the budget. Concurrent reservations cannot pass the ceiling.
- Structured provider logs that keep the existing JSON fields and omit credentials, raw bodies, and full URLs.

## Out of scope

Live provider SDKs, autonomous buyer discovery, LangGraph, company persistence, entity resolution, ranking, the frontend, Redis, Celery, pgvector, and AWS.

## Budget mapping

The architecture table is unchanged. Phase 3 enforces these operation ceilings, and settings may only lower them:

| Operation | Ceiling |
| --- | --- |
| Search call | `max_search_queries` (12) |
| LLM call | `max_llm_calls` (40) |
| Page fetch | `max_pages_per_company * max_discovered_companies` (100) |
| Procurement call | `max_search_queries` (12) |

There is no separate procurement cap and no dollar price. Fetch calls cannot exceed the pages that the existing company and page caps allow. Each attempt, including a retry, counts as an attempted operation and is not refunded. A reservation that is released before the call starts is not an attempt. Policy rejections made before a provider call, including SSRF and denylist blocks, do not consume the provider budget.

## URL policy note

Hostname checks are not complete SSRF protection. The policy resolves through an injected resolver and rejects the URL when any returned address is non-public. `ValidatedTarget.pinned_addresses` is the address set a future live transport must connect to. This phase does not open that connection. A later adapter must pin the socket to those addresses and must validate every redirect again. Tests use a fake resolver and do not query DNS.

## Acceptance criteria

The roadmap criteria for Phase 3, plus the budget and logging behavior above.

## Verification

From `backend/` on 2026-12-03, Python 3.12.16 and uv 0.13.10:

| Command | Result |
| --- | --- |
| `uv sync --locked` | Checked the locked environment |
| `uv run pytest` | 144 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | No issues in 24 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |

The 144 tests include the 12 Phase 2 offline home-appliance cases and the Phase 3 provider, URL, budget, retry, and logging tests. Those provider tests use fixtures. They are not live search, fetch, procurement, or model-accuracy results.

The API image `buyerscout-api:phase3-review` was built from the repository root. A temporary container published `127.0.0.1:18766`. `GET /health` returned 200 `{"status":"ok","service":"buyerscout-api","version":"0.1.0"}`. `GET /ready` returned 503 `{"status":"unavailable","database":"not_configured"}`. `POST /api/v1/product-intelligence` returned `analysis_source: fake_provider`. With the process working directory set to `/tmp`, the pack loaded from `/srv/buyerscout/config/industries`. The temporary container was stopped and removed. PostgreSQL was not started.
