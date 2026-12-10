# Phase 7: Dashboard

Status: quality gate passed on 2026-12-07. Phase 8 is in [phase-08-live-providers.md](phase-08-live-providers.md).

## Goal

Give the operator a local dashboard for the Phase 6 research API in fixture mode. The operator submits a run, watches it finish, reviews the qualified shortlist and the companies held off it, opens a company, and downloads CSV. Live providers stay off.

## Product policy

Accepted on 2026-12-07 and recorded in [ADR 004](../adr/004-us-market-presence-qualification.md):

- Verified U.S. market presence is mandatory for the qualified shortlist.
- Unknown, missing, or contradicted presence stays off that shortlist. The company, score, evidence, and reason remain stored and visible.
- A company headquartered outside the United States stays eligible when verified evidence shows relevant U.S. commercial activity.
- Scoring weights and the qualification threshold are unchanged.

## What landed

- `frontend/` is a Next.js, TypeScript, and Tailwind app. The button uses the shadcn-style composition of Radix Slot and class-variance-authority. Routes are `/`, `/runs/[id]`, and `/runs/[id]/companies/[companyId]`.
- The home page submits a home-appliances run for the United States. With demo mode on, the sample brief loads the offline catalog. Recent runs link back to their results. There is no chat surface. Creating a run sends an `Idempotency-Key` and reuses it for a retry of the same request.
- The run page polls until the run is terminal, separates the qualified shortlist from the other researched companies, and shows each failed gate. Company pages use the API `limit` and `offset`. The qualified and held counts come from the run progress, and a full page offers the next page. Export CSV is available for `completed` and `completed_partial`.
- The company page shows the normalized score, component bars, verified and inferred claims, evidence links and excerpts, buying signals, and U.S. presence. Headquarters are not inferred from the word "headquartered". Evidence links accept only `http` and `https` URLs without embedded credentials.
- The API allows the configured dashboard origin and the localhost alias of that same port. Methods are GET, POST, and OPTIONS. Request headers are `Content-Type` and `Idempotency-Key`. The allowlist is not `*`.
- Company JSON adds `us_presence`, `geographies`, and the evidence `excerpt`. Existing fields stay in place.
- Live mode stays off. `BUYERSCOUT_DEMO_MODE` defaults to false. Ordinary fake search returns no results. Demo mode serves the checked-in catalog in `backend/app/providers/demo_catalog.py`. The catalog is fixture provider output on reserved `*.example` hosts. It is not a user-supplied company list and it is not live discovery. The search index restarts for each research run, so a later demo run in the same process still receives the catalog. The API notice says when the shortlist is that catalog.

## Offline demonstration

The sample brief is the catalog description. Selecting importer, distributor, and wholesaler plans three queries, so a completed run records three searches and then stops with `no_new_domains`.

| Company | Domain | Result |
| --- | --- | --- |
| Harbor Appliance Imports | `importer.example` | Qualified. Verified U.S. importer. |
| Rheinwerk Kitchen Supply | `rheinwerk.example` | Qualified. Headquartered in Germany, with verified U.S. distribution. |
| Northline Appliance Supply | `northline.example` | Qualified. Verified U.S. distributor. Indirect signal, so a lower signal score. |
| Overseas Appliance Trading | `overseas.example` | Unqualified. Presence missing. Score stays above the threshold. The only failed gate is verified U.S. market presence. |
| Contested Supply Co | `contested.example` | Unqualified. Presence contradicted. |
| Atlas Trade Desk | `atlas.example` | Unqualified. Presence not found. |
| Summit Appliance Manufacturing | `summit.example` | Rejected. Competitor-only. Score and evidence kept. |

Screenshots from the desktop Playwright run:

- [../images/phase-07/01-create-run.png](../images/phase-07/01-create-run.png)
- [../images/phase-07/02-ranked-results.png](../images/phase-07/02-ranked-results.png)
- [../images/phase-07/03-foreign-headquarters.png](../images/phase-07/03-foreign-headquarters.png)
- [../images/phase-07/04-missing-us-presence.png](../images/phase-07/04-missing-us-presence.png)

## Boundaries

- No live Tavily, Firecrawl, SAM.gov, or Anthropic calls.
- No user accounts, outbound email, or public deployment.
- The task manager remains in-process. A restart does not resume a queued or running run.
- Fixture companies are not real buyers. The screen and the API notice say so.

## Run locally

PostgreSQL must be listening, and `BUYERSCOUT_DATABASE_URL` must name it. From `backend/`, with the Documents-folder environment path:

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

`BUYERSCOUT_WEB_ORIGIN` defaults to `http://127.0.0.1:3000`. `NEXT_PUBLIC_BUYERSCOUT_API_ORIGIN` defaults to `http://127.0.0.1:8000`. `BUYERSCOUT_LIVE_MODE` stays false. Set `BUYERSCOUT_DEMO_MODE=true` to serve the checked-in catalog. Leave it false for an empty fake-provider result.

## Verification

Commands from 2026-12-07, Python 3.12.16 and uv 0.13.10. The database was `postgres:16` published on `127.0.0.1:54334` as `buyerscout_test`.

| Check | Result |
| --- | --- |
| `uv run ruff check .` from `backend/` | All checks passed |
| `uv run mypy` | Success, 38 source files |
| `uv run pytest` with `BUYERSCOUT_TEST_DATABASE_URL` | 221 passed in 4.29s |
| `uv run pytest` without a test database | 198 passed, 23 skipped in 1.43s |
| `npm run lint`, `npm run typecheck`, `npm run build` | Passed. Next.js 16.5.1 |
| `npx playwright test` | 1 passed in 4.7s on desktop Chrome, viewport 1440×900 |
| Browser pass | Create, ranked results, Rheinwerk, Overseas, and CSV download on `127.0.0.1:3017` |

The 23 skipped tests are the PostgreSQL integration tests. Playwright used port 3017 because port 3000 was already in use. CI uses port 3000. The dashboard job runs lint, typecheck, the production build, and Playwright against PostgreSQL. It does not receive provider credentials. Playwright timing is a fixture-path check, not field latency.

## Quality gate

Checked on 2026-12-08, Python 3.12.16 and uv 0.13.10. The database was the existing `postgres:16` container `buyerscout-phase7-pg` on `127.0.0.1:54334`, database `buyerscout_test`.

| Check | Result |
| --- | --- |
| `uv run ruff check .` from `backend/` | All checks passed |
| `uv run mypy` | Success, 38 source files |
| `uv run pytest` with `BUYERSCOUT_TEST_DATABASE_URL` | 226 passed in 6.27s |
| `uv run pytest` without a test database | 202 passed, 24 skipped in 1.38s |
| Golden fixture | `OFFLINE_E2E_SECONDS 0.0289`, under the 5-second bound |
| `npm run lint`, `npm run typecheck`, `npm run build` | Passed. Next.js 16.5.1 |
| `npx playwright test` | 11 passed in 9.5s on desktop Chrome, viewport 1440×900 |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |
| Docker image | `docker build -f backend/Dockerfile -t buyerscout-phase7-gate:local .` completed |
| Image smoke | Health 200, ready 200, `demo_mode` false. Port published to `127.0.0.1:8001` only |

The 24 skipped tests are the PostgreSQL integration tests. Playwright used port 3018 because port 3000 was already in use. CI uses port 3000 and sets `BUYERSCOUT_DEMO_MODE=true` for the dashboard job. The container listens on `0.0.0.0` inside the image and was published only on loopback. The smoke container was removed after the check. Playwright timing is a fixture-path check, not field latency.
