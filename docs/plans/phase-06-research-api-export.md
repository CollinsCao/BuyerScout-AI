# Phase 6: Research API and CSV export

Status: merged on 2026-12-07 as `af385c388938e95afd478d0673d63e26ae29f6ee` (PR #6). The reviewed implementation commit remains `48995831d378cdf56dfd854ac59e13ab7eef4e3e`.

## Goal

Expose the offline research workflow over HTTP and export its persisted results as CSV. The dashboard and live providers stay out of this phase.

## What landed

- `POST /api/v1/research-runs` validates the product, geography, buyer roles, characteristics, and research limits, inserts a queued run, and returns 202 before the workflow finishes.
- `GET /api/v1/research-runs` and `GET /api/v1/research-runs/{run_id}` return status, timestamps, pack version and hash, stop reason, and progress counts.
- `GET /api/v1/research-runs/{run_id}/companies` returns ranked companies. The company route adds claims, roles, signals, and evidence.
- `POST /api/v1/research-runs/{run_id}/cancel` cancels a queued or running run. A terminal run returns 409, including a repeated cancel.
- `GET /api/v1/research-runs/{run_id}/export.csv` returns UTF-8 CSV for `completed` and `completed_partial` runs. Any other status returns 409.
- `GET /api/v1/industries` lists the loaded packs. An unknown id returns 404 `industry_not_found`.
- One in-process task manager owns the runs started by this process. It keeps strong references, allows one active task per run, and limits concurrent runs. The default limit is 2 and the setting cannot exceed 4.
- An idempotency replay is resolved before that concurrency limit. The same key and body return the original run even when the process is at the limit. A different body returns 409. If two inserts collide on the key, the same body returns the original row and does not start a second task or mark that run failed.
- Company rows are committed before the run is marked complete. If the final status write fails, the run is settled as `failed` rather than left `running`. A cancellation that already holds the row is not overwritten by completion.
- Alembic revision `0002_research_api` adds idempotency and progress columns. `0001_initial` was not edited. A fresh database already receives those columns from model metadata, so the new revision adds them only when they are missing.

## Task manager

The manager is a set of asyncio tasks inside the API process. It is not Celery, Redis, or a multi-worker queue. A second process cannot see these tasks, and a restart does not resume a run. Each execution opens one `ProviderRun`.

Shutdown cancels active tasks and waits for them to settle. Cancellation is cooperative. A provider call stops at its next await. A database transaction that has already started commits or rolls back with that transaction. The implementation does not kill threads.

The 600-second run deadline is also cooperative. The workflow checks the remaining time before a new provider call. It does not preempt a call that has already started, and it does not refund an attempt that already started.

## Restart policy

On startup the process marks every persisted `queued` or `running` run `failed`, with stop reason and error code `process_interrupted`. It does not report those runs as active or completed, and it does not start them again. There is no durable workflow resumption in this phase.

## Progress and results

Progress is counts and a stage name: queries executed, search budget consumed, companies discovered, unique companies, companies researched, qualified companies, and provider usage. The API does not invent a percentage.

Responses include `provider_mode: fake` and a notice that fixture companies are not real buyers. Ranking is the unrounded score ratio, then domain, then company id, with qualified companies before the others.

## CSV

The architecture columns are present in this order, followed by `provider_mode`:

`company_name`, `primary_domain`, `qualification`, `score`, `roles`, `us_presence`, `geography`, `product_relevance`, `buyer_role_score`, `geographic_score`, `commercial_fit_score`, `signal_score`, `evidence_score`, `top_signal`, `evidence_urls`, `run_id`, `provider_mode`.

`commercial_fit_score` is empty when that component does not apply. Text cells that start with `=`, `+`, `-`, `@`, tab, or carriage return get a leading single quote. Numeric score cells are written as numbers and are not prefixed. The response is UTF-8, `text/csv`, and `Content-Disposition: attachment`. No export file is stored.

## Security

The API is the local single-operator process. This phase does not add authentication or multi-tenancy. Live mode still fails at startup before a provider call. Request bodies, page sizes, and run budgets are bounded. Clients cannot raise the approved budget ceilings. Error responses use the existing error document and do not include stack traces or database passwords.

## Boundaries

- No live Anthropic, Tavily, Firecrawl, or SAM.gov calls.
- No dashboard, email, personal contacts, Redis, Celery, or distributed workers.
- No automatic resume after a process restart.
- Fixture results are not a real buyer list and are not an accuracy metric.

## Verification

Observed on 2026-12-06 from `backend/`, Python 3.12.16 and uv 0.13.10. These are fixture and local-container results, not live-provider accuracy.

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved 68 packages and checked 65 |
| `uv run pytest` without a test database | 194 passed, 22 skipped in 1.33s |
| `uv run pytest` with loopback `buyerscout_test` | 216 passed in 3.72s |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 37 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |
| Golden fixture | `OFFLINE_E2E_SECONDS 0.0163` |
| Docker image | `buyerscout-phase6:local` built from `docker build -f backend/Dockerfile .` |
| Alembic | `alembic upgrade head` on the smoke database left `0002_research_api (head)` |
| Container smoke | `GET /health` 200, `GET /ready` 200 with the database, product intelligence `analysis_source` `fake_provider`, `POST /api/v1/research-runs` 202, polled run `completed` / `no_new_domains` with an empty company page, CSV `content-type: text/csv; charset=utf-8` and an attachment filename, immediate cancel 202 `cancelled`, cancel of a finished run and a repeated cancel 409 `conflict`, unknown run 404 `run_not_found` |

The smoke API was published on `127.0.0.1:8000`. Its Postgres was published on `127.0.0.1:54335`. The repository tests used a separate Postgres on `127.0.0.1:54334`. Those containers and the smoke network were removed after the check. An immediate cancel of a second empty fixture run returned 202, and that run finished `cancelled`. Cancelling the already completed run returned 409. Started provider attempts are not refunded; that settlement is covered by the provider tests, not by this smoke call.
