# Phase 8.1 — Live discovery reliability

Phase 8.2 follows this plan in [phase-08-2-search-quality.md](phase-08-2-search-quality.md). The version 2 pack behavior below is the Phase 8.1 record. The current pack is version 3.

Status: implemented. The second live research run and the final validation were later executed. Their results are in [phase-08-2-search-quality.md](phase-08-2-search-quality.md). Run `1f9d3eef-79bb-45d6-b618-ebeb1364361c` persisted both of its two discovered candidates.

## What the first live run showed

Run `1f9d3eef-79bb-45d6-b618-ebeb1364361c` is `LIVE_RESEARCH_PARTIAL` and `ZERO_QUALIFIED_BUYERS`. Tavily completed one search. Anthropic completed four requests. Two trade-data pages were stored as companies, both fetches failed, and both scores were 0/85. The iteration cap stopped the second permitted search. That evidence is kept. This phase does not rewrite it into a success.

## Changes

- The home-appliances pack, version 2, adds commercial query intents. The planner ranks and deduplicates them without hardcoded buyers. After each batch, deterministic feedback selects the next unused intent from what the batch returned.
- Source classification separates a publisher from a provisional buyer. A supported organization name can spend one budgeted search. Explicit labels still work. Instruction text and an unsupported name do not create a company.
- The smoke ceiling is two iterations and two searches. Ordinary ceilings are unchanged.
- Fetch failures persist sanitized diagnostics. A failed attempt consumes budget and does not open another page when the distinct-URL ceiling is reached. Website denial is distinct from provider authentication. Protections on SSRF, pinning, redirects, size, and robots stay in place.
- Checkpoints store ids and counts after planning, search, and the terminal save. They do not resume a run.
- Migration `0005_historical_identity` marks older confirmed rows `legacy_unknown` unless a stored page excerpt contains the canonical name. Scores, evidence, qualification, and run outcomes stay in place.
- The dashboard formats timestamps in UTC, shows discovery records, provisional identity, and sanitized fetch failures. CORS stays an explicit origin.

## Remaining limits

Successful real-world buyer discovery has not been demonstrated. Search snippets still cannot verify a company. A site that refuses access is not fetched another way. Firecrawl and SAM.gov stay off. The full company-extraction schema has been validated offline only.

## Prepared retest

This retest was later executed as run `aa07d3f6-d2c9-499f-aa5e-9d9262578352`. The text below is the plan that was approved, not a statement that the run is still pending.

The next controlled run uses the same residential-dishwasher request and the smoke ceilings:

- 2 Tavily searches
- 2 results per query
- 8 Anthropic attempts
- 1 distinct page URL per company
- 3 fetch attempts in total (`1 page URL × 3 discovered companies`)
- 2 attempts per operation, including a retry of the same URL
- 2 redirect hops, each charged as a fetch attempt
- one cached robots.txt request per origin, inside the page attempt, not a second company page
- 2 iterations
- 120-second cooperative deadline
- Firecrawl and SAM.gov disabled
- no seeded buyers
- qualification threshold 60
- verified U.S. commercial presence required

Those ceilings can hold both searches and one company extraction. Planning uses 3 Anthropic calls. Each search uses 1 more. One extraction uses 1 more. Two iterations plus one extraction are 6 calls, inside the 8-call ceiling. This does not promise a qualified buyer.

Command, from `backend/`, only after a separate approval:

```text
UV_PROJECT_ENVIRONMENT=venv uv run python -m app.live_smoke research
```

Set `BUYERSCOUT_LIVE_MODE=true` and `BUYERSCOUT_LIVE_SMOKE_APPROVED=yes` in that process only. Keep demo mode, Firecrawl, and SAM.gov false.

The first query should be an official-company or other commercial intent. A market report should remain a discovery record and move the second query to a different commercial intent. A supported organization name can use the second search. A refused page is stored as a fetch failure. The smoke run does not request a second page URL for that company. None of that promises a qualified buyer. Zero qualified buyers remains a valid result.

## Offline verification on 2026-12-09

Observed on this tree, with PostgreSQL `buyerscout_test` on `127.0.0.1:54334`:

- `uv run ruff check .` passed.
- `uv run mypy` passed for 52 source files.
- `uv run pytest -q` passed 277 tests in 5.51s, including `test_historical_identity_migration_preserves_scores_and_outcomes`.
- Frontend lint, typecheck, and the Next.js 16.5.1 production build passed.
- Playwright passed 12 tests in 17.2s on desktop Chrome at 1440×900, using port 3019 because port 3000 was taken.
- `docker compose config --quiet` parsed. Image `buyerscout-phase81-gate:local` answered health 200 and ready 200 with `database: ok`. Live mode and demo mode were false. The container was removed after the check.

Fixture companies are not real buyers. This verification did not call Tavily, Firecrawl, SAM.gov, Anthropic, or an external website.
