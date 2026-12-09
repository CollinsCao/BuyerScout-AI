# Phase 8.1 — Live discovery reliability

Status: implemented offline. A second live research run is prepared and has not been executed.

## What the first live run showed

Run `1f9d3eef-79bb-45d6-b618-ebeb1364361c` is `LIVE_RESEARCH_PARTIAL` and `ZERO_QUALIFIED_BUYERS`. Tavily completed one search. Anthropic completed four requests. Two trade-data pages were stored as companies, both fetches failed, and both scores were 0/85. The iteration cap stopped the second permitted search. That evidence is kept. This phase does not rewrite it into a success.

## Changes

- The home-appliances pack, version 2, adds commercial query intents. The planner ranks and deduplicates them without hardcoded buyers.
- Source classification separates a publisher from a provisional buyer. Named leads require an explicit label and can spend one budgeted search.
- Iteration feedback is deterministic. The smoke ceiling is two iterations and two searches. Ordinary ceilings are unchanged.
- Fetch failures persist sanitized diagnostics. Website denial is distinct from provider authentication. Protections on SSRF, pinning, redirects, size, and robots stay in place.
- Checkpoints now store ids and counts after planning, search, and the terminal save.
- The dashboard formats timestamps in UTC, shows discovery records, provisional identity, and sanitized fetch failures. CORS stays an explicit origin.

## Remaining limits

Successful real-world buyer discovery has not been demonstrated. Search snippets still cannot verify a company. A site that refuses access is not fetched another way. Firecrawl and SAM.gov stay off. The full company-extraction schema has been validated offline only.

## Prepared retest, not executed

The next controlled run uses the same residential-dishwasher request and the smoke ceilings:

- 2 Tavily searches
- 2 results per query
- 8 Anthropic attempts
- 1 successful fetched page per company
- 2 iterations
- 120-second cooperative deadline
- Firecrawl and SAM.gov disabled
- no seeded buyers
- qualification threshold 60
- verified U.S. commercial presence required

Command, from `backend/`, only after a separate approval:

```text
UV_PROJECT_ENVIRONMENT=venv uv run python -m app.live_smoke research
```

Set `BUYERSCOUT_LIVE_MODE=true` and `BUYERSCOUT_LIVE_SMOKE_APPROVED=yes` in that process only. Keep demo mode, Firecrawl, and SAM.gov false.

The first query should now be an official-company or other commercial intent rather than only `product role geography`. A market report should remain a discovery record. A named lead can use the second search. A refused page should be stored as a fetch failure, and another public URL may be tried only inside the same fetch budget. None of that promises a qualified buyer. Zero qualified buyers remains a valid result.
