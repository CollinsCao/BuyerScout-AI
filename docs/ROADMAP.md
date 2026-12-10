# BuyerScout AI — Roadmap

Status: Phase 9 offline fixture evaluation is complete. REAL-WORLD BUYER DISCOVERY EFFECTIVENESS IS NOT ESTABLISHED. The benchmark uses fake provider responses. Live evaluation was not executed. Three bounded live research runs from Phase 8 finished partial, with zero qualified buyers and no verified commercial claim.
Last updated: 2026-12-10.

The first industry is `home_appliances`. [adr/003-home-appliances-and-phase-2.md](adr/003-home-appliances-and-phase-2.md) records that change and the Phase 2 scope.

The live MVP is Phases 1–8. Phase 7 is the local demo on fixture data. Phase 9 is the comprehensive benchmark and does not gate the first live run. Phases that introduce discovery, evidence, classification, deduplication, or scoring also add a feature-level fixture check in that phase. Contracts used by these phases are defined in [ARCHITECTURE.md](ARCHITECTURE.md). Identity, freshness, and configurable scoring decisions are in [adr/002-identity-and-scoring.md](adr/002-identity-and-scoring.md). The verified U.S. market-presence gate is in [adr/004-us-market-presence-qualification.md](adr/004-us-market-presence-qualification.md).

## Milestones

| Phase | Name | Outcome |
| --- | --- | --- |
| 0 | Planning | This document set. No application code. |
| 1 | Foundation | Python 3.12 API skeleton, health checks, tooling, and Compose file. |
| 2 | Product intelligence and ICP | Home appliances pack, fake LLM, product profile, ICP, and search plan. |
| 3 | Provider ports and safe fetch | Search, fetch, and procurement ports, fakes, SSRF policy, and a fail-closed composition root. The LLM port and fake exist from Phase 2. |
| 4 | Persistence | Domain tables, the first migration, and the pack version stored on a run. |
| 5 | Offline company research | Fixture discovery through dedup, evidence, roles, signals, and score. |
| 6 | Research API and CSV | Persisted runs, polling, cancellation, and export. |
| 7 | Dashboard | Local UI for the Phase 6 API in fixture mode. |
| 8 | Live providers | Explicitly enabled Tavily, page fetch, Firecrawl, SAM.gov, and Anthropic. |
| 9 | Evaluation | Reproducible metric report on a labeled fixture set. |

Phases 5 and 8 are the long poles. Phase 5 proves integrity on fixtures. Phase 8 validates the live provider path. It does not establish real-world buyer-discovery effectiveness.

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

## Phase 2 — Product intelligence and ICP

Plan: [plans/phase-02-product-intelligence.md](plans/phase-02-product-intelligence.md).

Acceptance criteria:

1. A fixture product description and the fake LLM produce a valid product profile, ICP, and at least one buyer-discovery query.
2. The request has no company-list field. Phase 2 does not search the web.
3. A fake LLM role or characteristic outside the home appliances pack is dropped or fails validation. It cannot be stored as a pack role.
4. A second invalid structured response fails with `llm_schema_invalid`.
5. The generic pack schema rejects a missing role list, a duplicate role id, an unknown top-level field, and a non-mapping document.
6. `config/industries/home_appliances.yaml` loads with the role ids and buyer-compatibility flags in the PRD.
7. Core modules contain no home-appliances branch. The pack id appears in configuration and fixtures, not in workflow conditionals.
8. The test process makes no outbound network calls. Output from the fake provider is labeled `fake_provider`.

## Phase 3 — Provider ports and safe fetch

Plan: [plans/phase-03-provider-ports.md](plans/phase-03-provider-ports.md).

Acceptance criteria:

1. `SearchProvider`, `PageFetchProvider`, `ProcurementProvider`, and `LlmProvider` exist with fake implementations used by tests.
2. URL policy blocks non-HTTP schemes, loopback, private, link-local, and metadata addresses, including a redirect whose target fails the same policy.
3. URL policy blocks the denylist hosts in [SECURITY.md](SECURITY.md) before a fetch adapter is called.
4. With live mode disabled, the composition root does not construct a live adapter. A test demonstrates that a live-mode request path returns `live_providers_disabled` without a socket call.
5. Retries follow `max_attempts`, and HTTP 400, 401, 403, and 404 are not retried.
6. CI remains free of provider credentials.

## Phase 4 — Persistence

The offline targeting behavior from the original Phase 4 plan is implemented in Phase 2. This phase adds the database.

Acceptance criteria:

1. The first Alembic migration creates the entities in the architecture data model, and a round-trip test stores a company, an evidence row, and a claim.
2. A run row stores the pack version and pack hash.
3. Tests use the database test strategy approved in that phase and make no outbound network calls.
4. Core modules still contain no industry branch. The pack id appears in configuration and fixtures, not in workflow conditionals.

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

1. `POST /api/v1/research-runs` returns 202 and a queued run for a valid home appliances request. `country` other than `US` returns `validation_error` and creates no run.
2. In fixture mode, polling reaches a terminal status and company detail includes evidence URLs, claim status, roles, and signals.
3. The same idempotency key and body return the original run. The same key with a different body returns 409.
4. CSV export for a `completed` or `completed_partial` run uses the column list in the architecture. Export of a running run returns 409.
5. Cancel returns 202 before the run is terminal and 409 after it is terminal.
6. Live mode remains off by default. The API test suite performs no paid or external calls.
7. `GET /api/v1/industries` lists `home_appliances`. An unknown industry id returns HTTP 404 and `industry_not_found`.

## Phase 7 — Dashboard

Acceptance criteria:

1. The local UI can submit a fixture-mode run, show progress, and render the ranked companies from the API.
2. A company page shows the score breakdown, verified and inferred claims, evidence links, and buying signals.
3. Rejected and unqualified companies stay visible with their failed gates.
4. The CSV control downloads the API export.
5. The UI contains no chat or free-form agent transcript.
6. Browser verification covers the create, review, and export path on a desktop viewport.
7. The offline demonstration uses the checked-in catalog when demo mode is explicit. Verified U.S. market presence is required for the qualified shortlist. A foreign headquarters remains eligible when that presence is verified. Unknown, missing, and contradicted presence stay visible with their scores and reasons.

Implemented in [plans/phase-07-dashboard.md](plans/phase-07-dashboard.md). The quality gate passed.

## Phase 8 — Live providers

Acceptance criteria:

1. Official documentation for each enabled provider is checked in the same phase, and [DATA_SOURCES.md](DATA_SOURCES.md) is updated to separate confirmed behavior from anything still unknown.
2. Live adapters are constructed only when live mode is enabled and the required credentials are present.
3. A recorded, secret-free fixture contract test exists for each adapter before a manual live call is attempted.
4. One operator-run live smoke, when credentials are available, persists companies whose URLs came back from the providers and records usage against the run budgets.
5. If credentials are not available, the phase records that blocker and does not substitute fabricated provider output.
6. CI still has no provider credentials and still passes the offline suite.

Completed as live-provider engineering validation. The plan is [plans/phase-08-live-providers.md](plans/phase-08-live-providers.md). Phase 8.1 is [plans/phase-08-1-discovery-reliability.md](plans/phase-08-1-discovery-reliability.md). Phase 8.2 is [plans/phase-08-2-search-quality.md](plans/phase-08-2-search-quality.md).

Tavily connectivity and Anthropic connectivity were verified. The full company-extraction schema was accepted on live research requests. Direct fetch retrieved public pages, including one page assessed as substantive. Adaptive query selection and a reserved fetch unit were demonstrated. Migration `0006_content_and_unprocessed` is the operator head, and the three historical runs were not rewritten.

| Run | Discovered | Persisted |
| --- | --- | --- |
| `1f9d3eef-79bb-45d6-b618-ebeb1364361c` | 2 | 2. This run did not drop a third candidate. |
| `aa07d3f6-d2c9-499f-aa5e-9d9262578352` | 3 | 2. The third provisional candidate was not stored. |
| `ec9d3313-c91e-4578-aa74-0b277e31c76c` | 3, plus one rejected discovery record | 3 scored companies. |

All three finished `completed_partial` with zero qualified buyers and no verified commercial claim. Firecrawl and SAM.gov stayed disabled and were not live-verified. Account dollar cost is unknown. From `backend/`, `uv run python -m app.live_smoke` remains preflight only.

## Phase 9 — Evaluation

The offline harness is complete. It scores the hand-authored `home_appliances_v1` fixture with fake provider responses. Headline Precision@K is pooled across the eleven cases, and per-case rows keep `insufficient_k` when a case is short. `recall` is candidate-discovery recall. `qualified_buyer_recall` is reported separately. Live evaluation was not executed. The handoff below is the benchmark the harness runs:

- A versioned labeled dataset, with no seeded buyer list supplied to discovery.
- Search relevance, candidate discovery, and source-classification metrics.
- Entity-resolution and evidence-accuracy metrics.
- Qualification precision and recall.
- Research latency, provider usage, and cost.
- A reproducible command that records the dataset id, pack hash, and whether the run was live.

Acceptance criteria:

1. The harness computes the metrics defined in [EVALUATION.md](EVALUATION.md) from a versioned home appliances fixture and its labels.
2. Each metric value is calculated by the harness or is null with a machine-readable reason. The report template does not contain pasted scores.
3. The fixture report sets `live` to false and includes the dataset id and pack hash.
4. The live-report command is a separate entry point and is not called by CI.
5. The README and [EVALUATION.md](EVALUATION.md) cite the command that was run and the report path. Fixture scores are not described as production precision.

The fixture command, from `backend/`, is:

```bash
uv run python -m app.evaluation --dataset home_appliances_v1 --output ../docs/evaluation/home_appliances_v1
```

The report is [docs/evaluation/home_appliances_v1/report.json](evaluation/home_appliances_v1/report.json). `live` is false. `python -m app.evaluation.live` is a separate command. CI does not call it. It refuses to start when live mode is off.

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
| SAM.gov covers federal notices only | Many appliance buyers are private companies | Label federal signals correctly. Do not treat SAM.gov as the discovery index. |
| Deterministic dedup misses renamed brands | Duplicate rows remain | Measure residual duplicates in Phase 9 before considering semantic matching. |
| Host Python is 3.13, project runtime is 3.12 | Local tests run on the wrong interpreter | CI and the API image pin 3.12. |
| Docker daemon was not verified | Compose-based checks may be blocked later | Phase 1 tests do not need a running daemon. |
| Fetched pages contain instructions or personal data | Prompt injection or privacy leakage | Untrusted-data handling and contact allowlist in the security doc. |
| Live calls cost money | Accidental spend in tests | Live mode defaults off. CI has no credentials. |

## Remaining limits

- Real-world buyer-discovery effectiveness is not established. The Phase 9 fixture report uses fake provider responses and is not a production precision claim. Live evaluation was not executed. Monetary cost is unknown.
- Firecrawl and SAM.gov are implemented, optional, disabled, and not live-verified.
- Account dollar cost for the three live runs is unknown.
