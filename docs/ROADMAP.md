# BuyerScout AI — Roadmap

Status: Phase 0 complete. Later phases are not approved.
Last updated: 2026-12-01.

The live MVP is Phases 1–8. Phase 7 is the local demo on fixture data. Phase 9 is the comprehensive benchmark and does not gate the first live run. Phases that introduce discovery, evidence, classification, deduplication, or scoring also add a feature-level fixture check in that phase. Contracts used by these phases are defined in [ARCHITECTURE.md](ARCHITECTURE.md). Identity, freshness, and configurable scoring decisions are in [adr/002-identity-and-scoring.md](adr/002-identity-and-scoring.md).

## Milestones

| Phase | Name | Outcome |
| --- | --- | --- |
| 0 | Planning | This document set. No application code. |
| 1 | Foundation | Python 3.12 API skeleton, health checks, tooling, and Compose file. |
| 2 | Domain and industry packs | Persistence model, first migration, and the Smart Parking pack. |
| 3 | Provider ports and safe fetch | Interfaces, fakes, SSRF policy, and a fail-closed composition root. |
| 4 | Targeting workflow | Product profile, ICP, and search queries from a fake LLM. |
| 5 | Offline company research | Fixture discovery through dedup, evidence, roles, signals, and score. |
| 6 | Research API and CSV | Persisted runs, polling, cancellation, and export. |
| 7 | Dashboard | Local UI for the Phase 6 API in fixture mode. |
| 8 | Live providers | Explicitly enabled Tavily, page fetch, Firecrawl, SAM.gov, and Anthropic. |
| 9 | Evaluation | Reproducible metric report on a labeled fixture set. |

Phases 5 and 8 are the long poles. Phase 5 proves integrity. Phase 8 proves real discovery and depends on vendor documentation that Phase 0 did not re-verify.

## Phase 0

Complete on 2026-12-01. The planning files listed in the README exist. No dependencies were installed and no services were started.

## Phase 1 — Foundation

Acceptance criteria:

1. The repository contains only the Phase 1 foundation slice from `docs/ARCHITECTURE.md`, plus the existing planning documents. Phase 1 does not add discovery, scoring, LLM, provider, or frontend code.
2. The API targets Python 3.12. `GET /health` returns HTTP 200 and `{"status":"ok","service":"buyerscout-api","version":"0.1.0"}` without opening a database connection or calling an external provider.
3. `GET /ready` returns HTTP 503 and `{"status":"unavailable","database":"not_configured"}` when `BUYERSCOUT_DATABASE_URL` is unset. A unit test covers that response without Docker and without network access.
4. Settings load from the environment. `.env.example` lists `BUYERSCOUT_ENVIRONMENT`, `BUYERSCOUT_LOG_LEVEL`, `BUYERSCOUT_DATABASE_URL`, `BUYERSCOUT_BIND_HOST`, `BUYERSCOUT_BIND_PORT`, and `BUYERSCOUT_LIVE_MODE`, and contains no secrets. `.env` is listed in `.gitignore`. `BUYERSCOUT_LIVE_MODE` defaults to false.
5. From `backend/`, `uv sync --locked`, `uv run pytest`, `uv run ruff check .`, and `uv run mypy` finish with zero errors.
6. GitHub Actions runs those commands on Python 3.12 and does not define Tavily, Firecrawl, SAM.gov, or Anthropic credentials.
7. `docker-compose.yml` defines PostgreSQL 16 and the test suite does not start it.
8. Log lines are JSON objects on stdout. A test shows a log record does not contain a sample secret placed in the environment.
9. README states the Phase 1 commands and states that buyer research is not implemented.
10. The Phase 1 tree contains no Redis, Celery, pgvector, AWS, or Next.js application.

Plan: [plans/phase-01-foundation.md](plans/phase-01-foundation.md).

## Phase 2 — Domain and industry packs

Acceptance criteria:

1. The generic pack schema rejects a missing role list, a duplicate role id, and an unknown top-level field.
2. `config/industries/smart_parking.yaml` loads. It defines `end_buyer`, `parking_operator`, `distributor`, `system_integrator`, `property_management_company`, `commercial_real_estate_owner`, `government_agency`, `competitor`, and `unknown` with the buyer-compatibility flags in the PRD.
3. The first Alembic migration creates the entities in the architecture data model, and a round-trip test stores a company, an evidence row, and a claim.
4. A run row stores the pack version and pack hash.
5. Tests use the database test strategy approved in that phase and make no outbound network calls.
6. Core modules still contain no Smart Parking branch. The pack name appears in configuration and fixtures, not in workflow conditionals.

## Phase 3 — Provider ports and safe fetch

Acceptance criteria:

1. `SearchProvider`, `PageFetchProvider`, `ProcurementProvider`, and `LlmProvider` exist with fake implementations used by tests.
2. URL policy blocks non-HTTP schemes, loopback, private, link-local, and metadata addresses, including a redirect whose target fails the same policy.
3. URL policy blocks the denylist hosts in [SECURITY.md](SECURITY.md) before a fetch adapter is called.
4. With live mode disabled, the composition root does not construct a live adapter. A test demonstrates that a live-mode request path returns `live_providers_disabled` without a socket call.
5. Retries follow `max_attempts`, and HTTP 400, 401, 403, and 404 are not retried.
6. CI remains free of provider credentials.

## Phase 4 — Targeting workflow

Acceptance criteria:

1. A fixture product description and a fake LLM produce a valid product profile, ICP, and at least one search query.
2. The run request has no company-list field, and the query planner has no seed-company input.
3. A fake LLM role or characteristic outside the Smart Parking pack is discarded or fails validation. It cannot be stored as a pack role.
4. A second invalid structured response on `interpret_product` or `build_icp` finishes the run as `failed` with `llm_schema_invalid`.
5. The test process makes no outbound network calls.

## Phase 5 — Offline company research

Acceptance criteria:

1. Companies in the fixture run are created only for URLs present in fixture provider results. A model-invented URL is discarded and recorded.
2. Two fixture results with the same registrable domain become one company with both evidence rows.
3. A snippet-only source leaves the related material claim unverified.
4. A competitor-only fixture company is `rejected`. A company with a verified buyer-compatible role remains eligible.
5. A company with no verified U.S. presence receives geographic relevance 0.
6. A golden fixture asserts the component points produced by the scoring rubric, including signal caps and a commercial-fit component omitted when no characteristics were requested.
7. A company with missing evidence does not gain points for the missing fact.
8. Iteration stops for `target_met`, `no_new_domains`, and `budget_exhausted`, and the terminal status matches the architecture status table.
9. The offline end-to-end fixture test completes in under 5 seconds and makes no outbound network calls.

## Phase 6 — Research API and CSV

Acceptance criteria:

1. `POST /api/v1/research-runs` returns 202 and a queued run for a valid Smart Parking request. `country` other than `US` returns `validation_error` and creates no run.
2. In fixture mode, polling reaches a terminal status and company detail includes evidence URLs, claim status, roles, and signals.
3. The same idempotency key and body return the original run. The same key with a different body returns 409.
4. CSV export for a `completed` or `completed_partial` run uses the column list in the architecture. Export of a running run returns 409.
5. Cancel returns 202 before the run is terminal and 409 after it is terminal.
6. Live mode remains off by default. The API test suite performs no paid or external calls.
7. `GET /api/v1/industries` lists `smart_parking`. An unknown industry id returns HTTP 404 and `industry_not_found`.

## Phase 7 — Dashboard

Acceptance criteria:

1. The local UI can submit a fixture-mode run, show progress, and render the ranked companies from the API.
2. A company page shows the score breakdown, verified and inferred claims, evidence links, and buying signals.
3. Rejected and unqualified companies stay visible with their failed gates.
4. The CSV control downloads the API export.
5. The UI contains no chat or free-form agent transcript.
6. Browser verification covers the create, review, and export path on a desktop viewport.

## Phase 8 — Live providers

Acceptance criteria:

1. Official documentation for each enabled provider is checked in the same phase, and [DATA_SOURCES.md](DATA_SOURCES.md) is updated to separate confirmed behavior from anything still unknown.
2. Live adapters are constructed only when live mode is enabled and the required credentials are present.
3. A recorded, secret-free fixture contract test exists for each adapter before a manual live call is attempted.
4. One operator-run live smoke, when credentials are available, persists companies whose URLs came back from the providers and records usage against the run budgets.
5. If credentials are not available, the phase records that blocker and does not substitute fabricated provider output.
6. CI still has no provider credentials and still passes the offline suite.

## Phase 9 — Evaluation

Acceptance criteria:

1. The harness computes the metrics defined in [EVALUATION.md](EVALUATION.md) from a versioned Smart Parking fixture and its labels.
2. Each metric value is calculated by the harness or is null with a machine-readable reason. The report template does not contain pasted scores.
3. The fixture report sets `live` to false and includes the dataset id and pack hash.
4. The live-report command is a separate entry point and is not called by CI.
5. The README or evaluation doc is updated with the command that was actually run and the report path. It is not updated with an unsupported performance claim.

## Suggested dependency order

```text
0 -> 1 -> 2 -> 3 -> 4 -> 5 -> 6 -> 7 -> 8 -> 9
```

Phase 9 can start once Phase 5 fixtures exist, and it is finished after the report command is real. Live evaluation stays outside CI.

## Complexity

The planning estimate is a moderate portfolio system: nine implementation phases, with most of the risk in evidence integrity and live-source quality rather than in the web framework. A single senior engineer can sequence the work phase by phase. This is not a calendar commitment.

## Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Vendor APIs differ from the planning assumptions | Live adapters slip or change shape | Confirm docs in Phase 8 before coding requests. Keep vendor fields inside adapters. |
| Models invent companies or URLs | False buyers reach the operator | URL membership checks and fixture tests in Phase 5. |
| SAM.gov covers federal notices only | Municipal parking demand is underrepresented | Label federal signals correctly. Do not treat SAM.gov as the discovery index. |
| Deterministic dedup misses renamed brands | Duplicate rows remain | Measure residual duplicates in Phase 9 before considering semantic matching. |
| Host Python is 3.13, project runtime is 3.12 | Local tests run on the wrong interpreter | CI and the API image pin 3.12. |
| Docker daemon was not verified | Compose-based checks may be blocked later | Phase 1 tests do not need a running daemon. |
| Fetched pages contain instructions or personal data | Prompt injection or privacy leakage | Untrusted-data handling and contact allowlist in the security doc. |
| Live calls cost money | Accidental spend in tests | Live mode defaults off. CI has no credentials. |

## Unresolved blockers

- Python 3.12 is not installed on the development host.
- The Docker daemon was not verified during Phase 0.
- Git is available, and this directory is not a repository. Initialization waits for an explicit request.
- Tavily, Firecrawl, SAM.gov, and Anthropic endpoint details, quotas, and prices were not re-verified on 2026-12-01.
- No decision has been made to spend provider credits.
