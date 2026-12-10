# Phase 8.2 — Search quality and evidence reliability

Phase 8.2 is a narrow reliability pass after the second controlled live research run. It does not add a provider, change the qualification threshold, or start Phase 9. The final validation has been executed. Phase 8 engineering validation is complete. Real-world buyer-discovery effectiveness is not established.

## What the live runs showed

All three runs were partial. None found a qualified buyer. None produced a verified commercial claim.

| Run | ID | Result | Persistence |
| --- | --- | --- | --- |
| First | `1f9d3eef-79bb-45d6-b618-ebeb1364361c` | `LIVE_RESEARCH_PARTIAL`, `ZERO_QUALIFIED_BUYERS` | 2 discovered and 2 persisted |
| Second | `aa07d3f6-d2c9-499f-aa5e-9d9262578352` | `LIVE_RETEST_PARTIAL`, `ENGINEERING_PARTIAL`, `COMPANY_EXTRACTION_LIVE_VERIFIED`, `PAGE_FETCHED_BUT_NO_VERIFIED_EVIDENCE`, `ZERO_QUALIFIED_BUYERS` | 3 discovered and 2 persisted |
| Final | `ec9d3313-c91e-4578-aa74-0b277e31c76c` | `LIVE_VALIDATION_PARTIAL`, `ENGINEERING_PASS`, `SUBSTANTIVE_CONTENT_ACQUIRED`, `NO_VERIFIED_COMMERCIAL_EVIDENCE`, `ZERO_QUALIFIED_BUYERS` | 3 discovered and 3 persisted |

The first run did not drop a third candidate. The second run accepted the full Anthropic company-extraction schema. Its fetched page was a cookie notice and navigation, so verification kept no facts. That run's third provisional candidate was not stored when the fetch reservation failed. The final run kept one fetch unit for the second iteration, assessed one retrieved page as substantive, accepted extraction, and stored every discovered candidate. It still kept no verified commercial claim. Offline tests do not establish real-world buyer-discovery accuracy.

## What changed

- Pack version 3 ranks wholesale catalogs, distributor listings, dealer networks, wholesale account applications, vendor partnerships, private-label sourcing, and commercial distribution ahead of a generic company query. No buyer name or domain is hardcoded.
- Market forecasts, statistics, and product roundups are contextual. Unknown pages are fetched after likely commercial pages and are not excluded by domain.
- Fused directory markers can be normalized provisionally. Product-category phrases are not organization names. The original text is kept.
- A later search iteration keeps one fetch unit when more than one remains. A lower-priority page does not spend a retry in that case. Started attempts are not refunded.
- Navigation, footers, and cookie text are removed before a content-quality check. Boilerplate does not receive the hashed-page evidence points and does not call company extraction.
- Discovered candidates that are not scored are stored as `unprocessed` with null scores. Historical scores and evidence are not rewritten.

The decision is [adr/007-search-quality-and-evidence.md](../adr/007-search-quality-and-evidence.md).

## Final validation

The command below was executed once on 2026-12-09. It used the existing smoke ceilings and the same residential dishwasher scenario. It did not use a seeded buyer list. The result is run `ec9d3313-c91e-4578-aa74-0b277e31c76c`.

```bash
cd backend
UV_PROJECT_ENVIRONMENT=venv uv run python -m app.live_smoke research
```

`python -m app.live_smoke` without `research` remains preflight only. Do not run `research` again unless the operator asks. Firecrawl and SAM.gov stay off.

## Phase 9 handoff, not implemented

Phase 9 measures buyer-discovery effectiveness. It is not started. The evaluation should define:

- A versioned labeled dataset. Discovery must not receive a seeded buyer list.
- Search relevance, candidate discovery, and source classification.
- Entity resolution and evidence accuracy.
- Qualification precision and recall.
- Research latency, provider usage, and cost.
- A reproducible report that records the dataset id, pack hash, and live or fixture mode.
