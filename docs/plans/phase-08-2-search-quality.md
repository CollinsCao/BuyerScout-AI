# Phase 8.2 — Search quality and evidence reliability

Phase 8.2 is a narrow reliability pass after the second controlled live research run. It does not add a provider, change the qualification threshold, or start Phase 9.

## What the live runs showed

Both runs were partial. Neither found a qualified buyer. Neither produced a verified commercial claim.

| Run | ID | Result |
| --- | --- | --- |
| First | `1f9d3eef-79bb-45d6-b618-ebeb1364361c` | `LIVE_RESEARCH_PARTIAL`, `ZERO_QUALIFIED_BUYERS` |
| Second | `aa07d3f6-d2c9-499f-aa5e-9d9262578352` | `LIVE_RETEST_PARTIAL`, `ENGINEERING_PARTIAL`, `COMPANY_EXTRACTION_LIVE_VERIFIED`, `PAGE_FETCHED_BUT_NO_VERIFIED_EVIDENCE`, `ZERO_QUALIFIED_BUYERS` |

The second run accepted the full Anthropic company-extraction schema. The fetched page was a cookie notice and navigation, so verification kept no facts. A third provisional candidate was not stored when the fetch reservation failed. Offline tests do not establish real-world buyer-discovery accuracy.

## What changed

- Pack version 3 ranks wholesale catalogs, distributor listings, dealer networks, wholesale account applications, vendor partnerships, private-label sourcing, and commercial distribution ahead of a generic company query. No buyer name or domain is hardcoded.
- Market forecasts, statistics, and product roundups are contextual. Unknown pages are fetched after likely commercial pages and are not excluded by domain.
- Fused directory markers can be normalized provisionally. Product-category phrases are not organization names. The original text is kept.
- A later search iteration keeps one fetch unit when more than one remains. A lower-priority page does not spend a retry in that case. Started attempts are not refunded.
- Navigation, footers, and cookie text are removed before a content-quality check. Boilerplate does not receive the hashed-page evidence points and does not call company extraction.
- Discovered candidates that are not scored are stored as `unprocessed` with null scores. Historical scores and evidence are not rewritten.

The decision is [adr/007-search-quality-and-evidence.md](../adr/007-search-quality-and-evidence.md).

## Prepared final validation

Do not run this until the operator asks. It uses the existing smoke ceilings and the same residential dishwasher scenario. It does not use a seeded buyer list.

```bash
cd backend
UV_PROJECT_ENVIRONMENT=venv uv run python -m app.live_smoke research
```

`python -m app.live_smoke` without `research` remains preflight only. Live mode must be on only inside that approved subprocess. Firecrawl and SAM.gov stay off.

## Phase 9 scenario, not implemented

A later evaluation can ask for wholesale distributors and dealer networks in the home-appliances pack, still discovered from public search, with no seeded company list. That scenario is not part of Phase 8.2 and has not been run.
