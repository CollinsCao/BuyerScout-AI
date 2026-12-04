# Phase 3 — Provider ports and safe fetch

Status: Implemented on 2026-12-03. Review fixes are on the same branch. Do not start company discovery.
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
- A budget ledger for search, fetch, procurement, and LLM calls. `open_run` creates that ledger for one run. Retries consume the budget. Concurrent reservations on the same run cannot pass the ceiling.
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

`ProviderRegistry` does not keep one ledger for the process. `open_run(run_id)` returns a `ProviderRun` with a new `BudgetLedger`. Calls on that object share it, including concurrent calls. A second `open_run`, even with the same id, gets another ledger. This is the run scope a later research API should keep. It is not that API. Limits passed to `open_run` may only be lower than or equal to the registry limits. A search or procurement request cannot name a different run from the `ProviderRun` that executes it.

A started attempt is settled exactly once. `ProviderError`, an unexpected exception, and `asyncio.CancelledError` all record the failure. Cancellation is re-raised and does not continue the retry loop. A started attempt is not released back to the budget.

## URL policy note

Hostname checks are not complete SSRF protection. The policy resolves through an injected resolver and rejects the URL when any returned address is non-public. Each accepted hop becomes a frozen `ConnectionTarget` on `FetchRequest.connection`: the original URL, scheme, hostname, port, and pinned IP addresses. A future live transport must connect to one of those addresses, use the original hostname only for the Host header and TLS server name, and must not reuse the pin for a redirect. This phase does not open that connection. Tests use a fake resolver and do not query DNS.

## Timeouts and the run deadline

Two clocks are separate:

| Limit | What it bounds | Status |
| --- | --- | --- |
| Request `timeout_seconds`, capped by the 5s connect and 20s read ceilings | The in-flight provider call | Implemented by `with_timeout` |
| `max_runtime_seconds` (600) | The monotonic deadline on one `ProviderRun` | Implemented for attempt admission and retry waits |

`open_run` sets the deadline to `clock + max_runtime_seconds` unless the caller passes an earlier deadline. `call_with_retry` does not start an attempt at or after that deadline, and it does not sleep for a retry that would pass it. An attempt that has already started is still stopped only by its request timeout. There is no research workflow in this phase, so the deadline does not cancel discovery, persistence, or a call that is already running. That end-to-end cancellation stays deferred.

## Provider logs

`attempt` is the try index of the current call, starting at 1. `budget_consumed` is the run ledger's cumulative attempted count for that operation. A second successful search in the same run logs `attempt` 1 and `budget_consumed` 2. Logs still omit credentials, raw bodies, and full URLs.

## Acceptance criteria

The roadmap criteria for Phase 3, plus the budget and logging behavior above.

## Verification

From `backend/` on 2026-12-03, after the review fixes, Python 3.12.16 and uv 0.13.10:

| Command | Result |
| --- | --- |
| `uv sync --locked` | Resolved 38 packages and checked 36 |
| `uv run pytest` | 158 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | No issues in 24 source files |
| `git diff --check` | No whitespace errors |

The 158 tests include the 12 Phase 2 offline home-appliance cases and the Phase 3 provider, URL, budget, retry, logging, and review-regression tests. Those provider tests use fixtures. They are not live search, fetch, procurement, or model-accuracy results. `docker compose config` was not rerun for this review fix.

The earlier Phase 3 commit built the API image `buyerscout-api:phase3-review` from the repository root. This review fix did not rebuild it. A temporary container published `127.0.0.1:18766`. `GET /health` returned 200 `{"status":"ok","service":"buyerscout-api","version":"0.1.0"}`. `GET /ready` returned 503 `{"status":"unavailable","database":"not_configured"}`. `POST /api/v1/product-intelligence` returned `analysis_source: fake_provider`. With the process working directory set to `/tmp`, the pack loaded from `/srv/buyerscout/config/industries`. The temporary container was stopped and removed. PostgreSQL was not started.
