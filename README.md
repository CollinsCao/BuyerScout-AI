# BuyerScout AI

BuyerScout AI is an autonomous B2B buyer-discovery and market-intelligence platform for international manufacturers. A user describes a product, a U.S. geography, buyer categories, and preferred company characteristics. The system discovers real U.S. companies from public sources, researches them, verifies evidence, classifies commercial roles, detects purchasing signals, and ranks qualified prospects.

The first industry is Home Appliances and Commercial Kitchen Equipment. The core system is industry-agnostic. Industry knowledge lives in versioned configuration packs.

Phase 2 turns a product description into a product profile, an ideal customer profile, and a search plan. Phase 3 adds offline search, fetch, and procurement ports, URL safety checks, and per-run budgets. Phase 4 stores research runs and company records in PostgreSQL. Phase 5 runs an offline company-research workflow on fixture provider results. Phase 6 exposes that workflow through the research HTTP API and CSV export. Phase 7 adds a local dashboard for that API. Phase 8 adds live provider adapters. Live mode stays off unless credentials are set. Three bounded live research runs finished partial. Engineering validation is complete, and real-world buyer-discovery effectiveness is not established. Qualification requires verified U.S. market presence. A company headquartered outside the United States remains eligible when that presence is verified.

## Status

| Item | State |
| --- | --- |
| Phase | 8 complete: live provider engineering validated. Buyer-discovery effectiveness is not established. |
| Repository | Private GitHub repository `CollinsCao/BuyerScout-AI` |
| Runtime | Python 3.12, dependencies locked with uv |
| Live providers | Disabled by default |
| Supported API runtime | Python 3.12 |

Planning baseline: 2026-12-01. Foundation checks below were run on 2026-12-02.

## Who it is for

An export sales, business-development, or market-intelligence user who needs a sourced shortlist of potential U.S. buyers and does not already have a company list.

## MVP outcome

After the live MVP (Roadmap Phases 1–8), one local research run can:

1. Accept a product description and targeting inputs.
2. Build a structured product profile and ideal customer profile.
3. Search approved public sources without a seed company list.
4. Persist real companies only when a retrieved URL supports them.
5. Classify each company into one or more commercial roles.
6. Attach evidence, separate verified facts from inferences, and record buying signals.
7. Rank companies with an explainable score.
8. Show the result in a dashboard and export CSV.

An empty result is a valid outcome. The system must not fill a shortlist with unsupported companies.

## Document map

| Document | Purpose |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Persistent instructions for implementation sessions |
| [docs/PRD.md](docs/PRD.md) | Product scope, requirements, and non-goals |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, contracts, models, and diagrams |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Milestones and acceptance criteria |
| [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) | Provider capabilities, assumptions, and limits |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Metric definitions and fixture-versus-live rules |
| [docs/SECURITY.md](docs/SECURITY.md) | Security, privacy, and cost controls |
| [docs/adr/001-architecture.md](docs/adr/001-architecture.md) | Modular monolith decision |
| [docs/adr/002-identity-and-scoring.md](docs/adr/002-identity-and-scoring.md) | Identity, freshness, and configurable scoring |
| [docs/adr/003-home-appliances-and-phase-2.md](docs/adr/003-home-appliances-and-phase-2.md) | First industry and Phase 2 scope |
| [docs/adr/004-us-market-presence-qualification.md](docs/adr/004-us-market-presence-qualification.md) | Verified U.S. market presence gate |
| [docs/plans/phase-01-foundation.md](docs/plans/phase-01-foundation.md) | Phase 1 implementation plan |
| [docs/plans/phase-02-product-intelligence.md](docs/plans/phase-02-product-intelligence.md) | Phase 2 implementation plan |
| [docs/plans/phase-03-provider-ports.md](docs/plans/phase-03-provider-ports.md) | Phase 3 implementation plan |
| [docs/plans/phase-07-dashboard.md](docs/plans/phase-07-dashboard.md) | Phase 7 implementation plan |
| [docs/plans/phase-08-live-providers.md](docs/plans/phase-08-live-providers.md) | Phase 8 implementation plan |
| [docs/plans/phase-08-1-discovery-reliability.md](docs/plans/phase-08-1-discovery-reliability.md) | Phase 8.1 discovery reliability |
| [docs/plans/phase-08-2-search-quality.md](docs/plans/phase-08-2-search-quality.md) | Phase 8.2 search quality and evidence reliability |
| [docs/adr/006-discovery-and-iteration.md](docs/adr/006-discovery-and-iteration.md) | Source classification and bounded iteration |
| [docs/adr/007-search-quality-and-evidence.md](docs/adr/007-search-quality-and-evidence.md) | Search quality, content checks, and partial results |

## Architecture in brief

BuyerScout AI is a modular monolith. One FastAPI application hosts the HTTP API, one LangGraph workflow, provider adapters, and PostgreSQL persistence. Deterministic code handles validation, filtering, deduplication, scoring, and business rules. The LLM is used only for language understanding and structured extraction. Redis, Celery, pgvector, and AWS are deferred until a later decision record shows they are necessary.

The canonical design is [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The decision records are [docs/adr/001-architecture.md](docs/adr/001-architecture.md), [docs/adr/002-identity-and-scoring.md](docs/adr/002-identity-and-scoring.md), [docs/adr/003-home-appliances-and-phase-2.md](docs/adr/003-home-appliances-and-phase-2.md), and [docs/adr/004-us-market-presence-qualification.md](docs/adr/004-us-market-presence-qualification.md).

## Run the Phase 1 checks

From `backend/`, with Python 3.12:

```text
uv sync --locked
uv run pytest
uv run ruff check .
uv run mypy
```

These commands do not start PostgreSQL and do not call a paid API. Buyer research is not implemented.

On macOS, a repository under `Documents` or `Desktop` can mark every file inside `.venv` as hidden. Python 3.12 skips hidden `.pth` files, so the editable install is ignored and `import app` only succeeds when the working directory is `backend/`. Pytest `pythonpath` and mypy `mypy_path` are not set, because those settings would hide that failure. Use a virtual environment whose path is not a dot-directory, then point `.venv` at it:

```text
UV_PROJECT_ENVIRONMENT=venv uv sync --locked
ln -sfn venv .venv
```

`venv/` is gitignored. `tests/test_install.py` imports the application with `PYTHONSAFEPATH=1` from a temporary directory. That test fails when the editable `.pth` file is skipped.

Local results on 2026-12-02, Python 3.12.16 and uv 0.13.10, after the install check above:

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved and installed the locked environment |
| `uv run pytest` | 20 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 7 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |
| `GET /health` on 127.0.0.1:8765, process started from `/tmp` | HTTP 200 `{"status":"ok","service":"buyerscout-api","version":"0.1.0"}` |
| `GET /ready` with no database URL | HTTP 503 `{"status":"unavailable","database":"not_configured"}` |

The Docker image was not built, and a live PostgreSQL connection was not opened. `GET /ready` returns `database: ok` only after a real probe succeeds.

## Phase 2 product intelligence

`POST /api/v1/product-intelligence` returns a product profile, an ideal customer profile, and a search plan. The response `analysis_source` is `fake_provider`. That is offline fixture behavior, not a live model analysis. The route does not discover companies.

From `backend/`, the same four commands cover Phase 1 and Phase 2. Local results on 2026-12-02, after this phase:

| Check | Result |
| --- | --- |
| `uv sync --locked` | Installed the locked environment, including PyYAML |
| `uv run pytest` | 50 passed, including 12 offline home-appliance cases |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 16 source files |
| `git diff --check` | No whitespace errors |

The 12 evaluation cases are fixture checks. They are not a precision, recall, or live-model accuracy result. No paid API was called.

Start the API locally with:

```text
cd backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Copy `.env.example` to `.env` only when you need local overrides. `.env` is gitignored.

## Phase 3 provider ports

Search, page fetch, and procurement calls go through typed ports and deterministic fakes. Live mode stays off. Turning it on rejects the process with `live_providers_disabled` and does not construct a live adapter. Fake results use `provider_mode: fake`. That is offline fixture behavior, not a live provider result and not a model-accuracy score.

The URL policy rejects non-public targets, metadata names, the denylist, and unsafe redirects before a fetch adapter is called. An accepted hop is copied onto the fetch request as a frozen connection target: original hostname, scheme, port, and pinned addresses. Hostname checks are not complete SSRF protection, and this phase does not open a socket. The live-transport rules are in [docs/SECURITY.md](docs/SECURITY.md). No paid API is called.

Each `open_run` call has its own budget. Concurrent calls on that run share it. A request timeout stops one in-flight call. The 600-second run deadline separately stops a new attempt or a retry wait; it does not cancel a call that has already started.

From `backend/`, the same four commands cover Phases 1–3. Local results on 2026-12-03, Python 3.12.16 and uv 0.13.10:

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved 38 packages and checked 36 in the locked environment |
| `uv run pytest` | 158 passed, including the 12 offline home-appliance cases |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 24 source files |
| `git diff --check` | No whitespace errors |
| API image smoke test | `GET /health` 200, `GET /ready` 503 `not_configured`, product intelligence `analysis_source` `fake_provider` |

The image was built with `docker build -f backend/Dockerfile .`. The temporary container was removed after the smoke test. PostgreSQL was not started.

## Phase 4 persistence

Research runs, companies, evidence, claims, roles, and buying signals are stored in PostgreSQL. A company id is an internal UUID. Score components are integers. The API still starts when `BUYERSCOUT_DATABASE_URL` is unset, and startup does not run a migration.

From `backend/` on 2026-12-04, Python 3.12.16 and uv 0.13.10:

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved 42 packages and checked 40 |
| `uv run pytest` without a test database | 163 passed, 7 skipped |
| `uv run pytest` with the isolated `buyerscout_test` database | 170 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 29 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |

The seven skipped tests are the PostgreSQL integration tests. They run when `BUYERSCOUT_TEST_DATABASE_URL` names loopback `buyerscout_test`. Those tests are fixture round trips, not live-provider results.

## Phase 5 offline company research

The research workflow discovers companies only from fixture search results, resolves them by registrable domain, and qualifies them with the home-appliances pack. The golden shortlist below is a hand-authored fixture. It is not a real-world buyer list and it is not an accuracy score.

From `backend/` on 2026-12-06, Python 3.12.16 and uv 0.13.10:

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved 68 packages and checked 65 |
| `uv run pytest` without a test database | 185 passed, 8 skipped |
| `uv run pytest` with the isolated `buyerscout_test` database | 193 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 34 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |
| Docker image | `docker build -f backend/Dockerfile .` completed |
| Golden fixture | 0.0272 seconds, under the 5-second bound |

The eight skipped tests in that table are the PostgreSQL integration tests from Phase 5. They run only against loopback `buyerscout_test`.

## Phase 6 research API and CSV

`POST /api/v1/research-runs` returns 202 and a queued run. The workflow continues in the API process. Results and CSV export are available after the run reaches `completed` or `completed_partial`. Responses label `provider_mode` as `fake`. Fixture companies are not real buyers.

The task manager is in-process. It does not resume a run after a restart. Startup marks leftover `queued` and `running` rows `failed` with `process_interrupted`.

Publish the API on `127.0.0.1` only. Phase 6 does not add live providers. The dashboard arrived in Phase 7.

From `backend/` on 2026-12-06, Python 3.12.16 and uv 0.13.10:

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved 68 packages and checked 65 |
| `uv run pytest` without a test database | 194 passed, 22 skipped |
| `uv run pytest` with the isolated `buyerscout_test` database | 216 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 37 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |
| Docker image | `docker build -f backend/Dockerfile -t buyerscout-phase6:local .` completed |
| Alembic on the smoke database | `0002_research_api` at head |
| Container smoke | Health 200, ready 200, product intelligence `fake_provider`, create 202, empty fixture run `completed` / `no_new_domains`, CSV `text/csv` attachment, immediate cancel 202, finished and repeated cancel 409 |
| Golden fixture | 0.0163 seconds, under the 5-second bound |

The 22 skipped tests are the PostgreSQL integration tests. They run only against loopback `buyerscout_test`. The container smoke used a separate Postgres on `127.0.0.1:54335` and published the API on `127.0.0.1:8000`. Those containers were removed after the check. Fixture companies are not real buyers, and the golden timing is not field latency.

## Phase 7 dashboard

The dashboard is a local Next.js app in `frontend/`. It submits a research run, shows the qualified shortlist separately from companies that failed a gate, opens the score, claims, evidence, and buying signals, and downloads the CSV. There is no chat surface.

Verified U.S. market presence is required for the shortlist. In the offline catalog, Rheinwerk Kitchen Supply's source text says it is headquartered in Germany, and it stays qualified because its U.S. distribution is verified. The company page shows that source text. It does not infer a headquarters fact from the word. Overseas Appliance Trading, Contested Supply Co, and Atlas Trade Desk stay off the shortlist with their scores and reasons. Summit Appliance Manufacturing stays rejected as competitor-only. These companies come from the checked-in catalog only when demo mode is on. They are not real buyers.

Start PostgreSQL, then from `backend/`:

```text
UV_PROJECT_ENVIRONMENT=venv uv run alembic upgrade head
BUYERSCOUT_DEMO_MODE=true UV_PROJECT_ENVIRONMENT=venv uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

From `frontend/`:

```text
npm ci
npm run build
npm run start -- --hostname 127.0.0.1 --port 3000
```

Keep `BUYERSCOUT_LIVE_MODE` false. `BUYERSCOUT_DEMO_MODE` defaults to false, which leaves ordinary fake search empty. Set it to true for the checked-in catalog. The dashboard calls `NEXT_PUBLIC_BUYERSCOUT_API_ORIGIN`, which defaults to `http://127.0.0.1:8000`. The API allows that browser origin only when it matches `BUYERSCOUT_WEB_ORIGIN`, plus the `127.0.0.1` and `localhost` alias of that same port. The two ports must be the same number. If another application is already on port 3000, start the dashboard on a free port and set `BUYERSCOUT_WEB_ORIGIN` to that exact origin. Do not use a wildcard CORS origin.

Screenshots from the desktop run are in [docs/images/phase-07/](docs/images/phase-07/).

From this session on 2026-12-07, Python 3.12.16 and uv 0.13.10. PostgreSQL was `postgres:16` on `127.0.0.1:54334`, database `buyerscout_test`.

| Check | Result |
| --- | --- |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 38 source files |
| `uv run pytest` with `buyerscout_test` | 221 passed in 4.29s |
| `uv run pytest` without a test database | 198 passed, 23 skipped in 1.43s |
| `npm run lint` | Passed |
| `npm run typecheck` | Passed |
| `npm run build` | Next.js 16.5.1 compiled successfully |
| `npx playwright test` | 1 passed in 4.7s, desktop Chrome at 1440×900 |
| `git diff --check` | No whitespace errors |

The 23 skipped tests are the PostgreSQL integration tests. They run only against loopback `buyerscout_test`. Playwright used port 3017 because port 3000 was already taken on this machine. CI uses port 3000. The Playwright timing is a fixture-path check. It is not field latency. Fixture companies are not real buyers.

The quality gate on 2026-12-08, still on Python 3.12.16, uv 0.13.10, and the same `buyerscout_test` database on `127.0.0.1:54334`, recorded `uv run ruff check .` clean, mypy success for 38 files, 226 pytest passes in 6.27s with the database, 202 passes and 24 skips in 1.38s without it, and the golden fixture at 0.0289 seconds. Frontend lint, typecheck, and the Next.js 16.5.1 production build passed. Playwright passed 11 tests in 9.5s on desktop Chrome at 1440×900, using port 3018 because port 3000 was taken. `git diff --check` was clean. `docker compose config --quiet` parsed, and `docker build -f backend/Dockerfile -t buyerscout-phase7-gate:local .` completed. The image answered health 200 and ready 200 with `demo_mode` false, published only on `127.0.0.1:8001`. The smoke container was removed after the check.

## Phase 8 live providers

Live mode stays off. Fake mode still makes no provider call and can return no companies. Demo mode still serves the checked-in catalog and labels it `demo`. A research run stores that mode, so a finished demo run stays demo if the process later runs live.

Turning live mode on requires `BUYERSCOUT_TAVILY_API_KEY`, `BUYERSCOUT_ANTHROPIC_API_KEY`, and a documented `BUYERSCOUT_ANTHROPIC_MODEL`. Firecrawl and SAM.gov stay off unless their enable flags and keys are set. Missing credentials refuse startup. They do not load fixtures. Direct fetch dials the address pinned by the URL policy. Dollar cost stays unknown.

No paid API was called for the 2026-12-08 implementation gate. From `backend/`, `uv run python -m app.live_smoke` is preflight only. It prints `LIVE_SMOKE_PENDING` until the operator sets live mode, credentials, and `BUYERSCOUT_LIVE_SMOKE_APPROVED=yes`. `check tavily`, `check anthropic`, and `research` are separate commands. That gate did not run them. The later controlled runs are in the Phase 8 final status below.

Checked on 2026-12-08, Python 3.12 via uv, against a new Postgres published only on `127.0.0.1:54336` with database `buyerscout_test`:

| Check | Result |
| --- | --- |
| `uv run pytest` with `buyerscout_test` | 240 passed in 4.58s |
| `uv run pytest` without a test database | 215 passed, 25 skipped in 2.74s |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 49 source files |
| `npm run lint` | Passed |
| `npm run typecheck` | Passed |
| `npm run build` | Next.js 16.5.1 compiled successfully |
| `npx playwright test` | 11 passed in 10.9s, desktop Chrome at 1440×900, web port 3001 |
| `docker compose config --quiet` | Configuration parsed |
| `uv run alembic current` on `127.0.0.1:54336` | `0003_provider_mode` (head) |
| `docker build -f backend/Dockerfile -t buyerscout-phase8:local .` | Image built |
| Image on `127.0.0.1:8001` | Health 200 and ready 200 with `database: ok`. Live mode and demo mode were false. The container was removed after the check. |

The 25 skipped tests are the PostgreSQL integration tests. Playwright used port 3001 because port 3000 was already taken. Those runs used demo mode and did not call Tavily, Firecrawl, SAM.gov, or Anthropic. Fixture companies are not real buyers.

The quality gate on 2026-12-08 used a new Postgres published only on `127.0.0.1:54337` with database `buyerscout_test`. No provider call left the machine.

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved 68 packages; checked 65 packages |
| `uv run pytest` without a test database | 234 passed, 25 skipped in 1.71s |
| `uv run pytest` with `buyerscout_test` | 259 passed in 5.59s |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 49 source files |
| `npm run lint` | Passed |
| `npm run typecheck` | Passed |
| `npm run build` | Next.js 16.5.1 compiled successfully |
| `npx playwright test` | 11 passed in 12.1s, desktop Chrome at 1440×900, web port 3019 |
| `docker compose config --quiet` | Configuration parsed |
| `uv run alembic current` on `127.0.0.1:54337` | `0003_provider_mode` (head) |
| `docker build -f backend/Dockerfile -t buyerscout-phase8-qg:local .` | Image built |
| Image on `127.0.0.1:8001` | Health 200 and ready 200 with `database: ok`. The container was started with live mode and demo mode false, then removed. |

Playwright used demo mode. The API container did not call Tavily, Firecrawl, SAM.gov, or Anthropic. `check` and `research` were not run.

## Phase 8.1 discovery reliability

The first controlled live research run, `1f9d3eef-79bb-45d6-b618-ebeb1364361c`, was `LIVE_RESEARCH_PARTIAL` with `ZERO_QUALIFIED_BUYERS`. It discovered two candidates and persisted both. It did not drop a third candidate. Phase 8.1 separates trade-data publishers from buyer candidates, plans more than one commercial query intent, and records sanitized fetch failures.

The second controlled live research run, `aa07d3f6-d2c9-499f-aa5e-9d9262578352`, was also partial. Its classifications were `LIVE_RETEST_PARTIAL`, `ENGINEERING_PARTIAL`, `COMPANY_EXTRACTION_LIVE_VERIFIED`, `PAGE_FETCHED_BUT_NO_VERIFIED_EVIDENCE`, and `ZERO_QUALIFIED_BUYERS`. The full Anthropic company-extraction schema was accepted. It discovered three provisional candidates and persisted two. The third was not stored when fetch reservation failed. No verified commercial claim was kept.

## Phase 8.2 search quality and evidence reliability

Phase 8.2 addresses the search, classification, name, fetch-budget, content-quality, and partial-persistence defects observed in those runs. The home-appliances pack is version 3. The qualification threshold remains 60. Offline tests do not establish real-world buyer-discovery accuracy.

## Phase 8 final status

Status: **COMPLETED — LIVE PROVIDER ENGINEERING VALIDATED.** Real-world buyer-discovery effectiveness is not established. This is not a proven production buyer-discovery platform.

Engineering validation and business evaluation are separate. The live path can search, fetch, extract, score, and persist inside explicit budgets. It has not produced a verified commercial claim or a qualified buyer.

| Run | ID | Result | Candidates |
| --- | --- | --- | --- |
| First | `1f9d3eef-79bb-45d6-b618-ebeb1364361c` | `LIVE_RESEARCH_PARTIAL`, `ZERO_QUALIFIED_BUYERS` | 2 discovered and 2 persisted |
| Second | `aa07d3f6-d2c9-499f-aa5e-9d9262578352` | `LIVE_RETEST_PARTIAL`, `ENGINEERING_PARTIAL`, `COMPANY_EXTRACTION_LIVE_VERIFIED`, `PAGE_FETCHED_BUT_NO_VERIFIED_EVIDENCE`, `ZERO_QUALIFIED_BUYERS` | 3 discovered and 2 persisted |
| Final | `ec9d3313-c91e-4578-aa74-0b277e31c76c` | `LIVE_VALIDATION_PARTIAL`, `ENGINEERING_PASS`, `SUBSTANTIVE_CONTENT_ACQUIRED`, `NO_VERIFIED_COMMERCIAL_EVIDENCE`, `ZERO_QUALIFIED_BUYERS`, `READY_FOR_FINAL_REVIEW` | 3 discovered and 3 persisted, plus one rejected discovery record |

Tavily connectivity and Anthropic connectivity were verified. The full company-extraction schema was accepted on live research requests. Direct fetch retrieved public HTTP pages, including one substantive page on the final run. Adaptive query selection and fetch-budget reservation were demonstrated. The operator database is at Alembic `0006_content_and_unprocessed`. The three runs keep their original evidence, scores, qualification, usage, statuses, stop reasons, and pack versions. Firecrawl and SAM.gov stayed disabled and were not live-verified. Account dollar cost is unknown.

The final offline gate on 2026-12-09 did not call Tavily, Firecrawl, SAM.gov, Anthropic, or an external website.

| Check | Result |
| --- | --- |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 53 source files |
| `uv run pytest -q` with loopback `buyerscout_test` | 290 passed in 8.58s |
| `npm run lint`, `npm run typecheck`, `npm run build` | Passed. Next.js 16.5.1 compiled successfully |
| `npm run test:e2e` | 13 passed in 16.5s, desktop Chrome at 1440×900, web port 3019 |
| `docker compose config --quiet` | Configuration parsed |
| Image `buyerscout-phase8-final:local` on `127.0.0.1:8001` | Health 200 and ready 200 with `database: ok`. Live mode and demo mode were false. The container was removed. |
| `git diff --check` | No whitespace errors |
| Secret scan of the branch diff | Fixture placeholders and `Bearer` header templates only |

Playwright used port 3019 because port 3000 was already taken. The four existing Phase 7 screenshots were restored after that run.

## Phase 9 fixture evaluation

The offline harness scores `home_appliances_v1` against hand-authored gold labels. Discovery receives the research input and the offline provider responses. It does not receive the gold buyer list. The held-out domain `unretrieved-buyer.example` is labeled relevant and is absent from those responses.

This is an offline fixture benchmark. `live` is false. It is not a live research observation and it is not production precision. Real-world buyer-discovery effectiveness is unmeasured. Live evaluation was not executed.

| Item | Value |
| --- | --- |
| Dataset | `home_appliances_v1` version 1 |
| Industry pack | `home_appliances` `abdd1721639011e95f07e00c34f80030b9eae53e26a247a3a75a7ecf7a83096a` |
| Command | `uv run python -m app.evaluation --dataset home_appliances_v1 --output ../docs/evaluation/home_appliances_v1` |
| Report | [docs/evaluation/home_appliances_v1/report.json](docs/evaluation/home_appliances_v1/report.json) |

The command above wrote that report from `backend/`. The same rows are in [report.md](docs/evaluation/home_appliances_v1/report.md). The benchmark uses fake provider responses. These are fixture values. They are not production precision, and they are not evidence that BuyerScout has discovered real qualified buyers.

Headline precision is pooled. Qualified companies from all 11 cases are ranked together. That is not single-request Precision@K. Per-case rows keep `insufficient_k` when a case has fewer than 5 or 10 qualified companies. Macro precision is the unweighted mean of the per-case values that have a denominator.

`recall` is candidate-discovery recall: 16 of 17 relevant domains appear on some persisted company, including unqualified and unprocessed rows. `qualified_buyer_recall` is 13 of 17. The held-out buyer is the discovery miss. `snippet-catalog.example` and both Willow companies are returned without qualifying.

| Metric | Aggregation | Numerator | Denominator | Value | Reason |
| --- | --- | --- | --- | --- | --- |
| `precision_at_5` | pooled | 5 | 5 | 1 | |
| `precision_at_10` | pooled | 10 | 10 | 1 | |
| `precision_available` | pooled | 13 | 14 | 0.928571 | |
| `precision_available` | macro | | 4 cases | 0.75 | |
| `recall` | pooled | 16 | 17 | 0.941176 | |
| `qualified_buyer_recall` | pooled | 13 | 17 | 0.764706 | |
| `buyer_role_exact_set_accuracy` | pooled | 16 | 21 | 0.761905 | |
| `evidence_integrity` | pooled | 33 | 33 | 1 | |
| `claim_support` | pooled | 31 | 33 | 0.939394 | |
| `duplicate_rate` | pooled | 1 | 1 cluster | 1 | |
| `false_merge_count` | pooled | 0 | 1 cluster | 0 | |
| `dollar_cost` | pooled | | | null | `price_table_absent` |
| `cost_per_qualified_buyer` | pooled | | | null | `price_table_absent` |
| `median_latency_ms` | pooled | | | 0 | Stored fixture timestamps match. |

The duplicate rate uses one gold cluster, predicted as two companies. It is not a statement that every company is duplicated. `quartz-template.example` is the qualified company that is not a relevant buyer, and both of its predicted claims are judged unsupported. Provider usage on this fixture is 30 fake search calls, 20 fake page fetches, 82 fake LLM calls, and 0 procurement calls. Token counts are null because the fake provider does not return them. No provider price table is checked in, so monetary cost is unknown. `fixture_execution_ms` in the report is a local monotonic diagnostic and is not field latency.

The offline gate on 2026-12-10 did not call Tavily, Firecrawl, SAM.gov, Anthropic, or an external website. Frontend, Playwright, and the Docker image were left unchanged, so those checks were not re-run.

| Check | Result |
| --- | --- |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 62 source files |
| `uv run pytest -q` with loopback `buyerscout_test` | 307 passed in 7.89s |
| Offline evaluation command above | Wrote the report with `live` false and `provider_mode` fake |
| `git diff --check` | No whitespace errors on the text diff |
| Secret scan of the Phase 9 files | No provider credentials |

## How to work in this repository

1. Read [AGENTS.md](AGENTS.md) and the active phase plan.
2. Stay inside the approved phase.
3. Use test-driven development.
4. Keep offline tests free of paid API calls.
5. Commit or push only when the user explicitly asks.
