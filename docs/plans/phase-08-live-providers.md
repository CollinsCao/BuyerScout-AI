# Phase 8: Live providers

Status: COMPLETED — LIVE PROVIDER ENGINEERING VALIDATED on 2026-12-09. REAL-WORLD BUYER DISCOVERY EFFECTIVENESS NOT YET ESTABLISHED. Do not start Phase 9 implementation.

## Goal

Discover companies from provider URLs when the operator turns live mode on. Fake mode and demo mode stay offline. A missing credential fails closed.

## Modes

| Mode | Settings | Network | Result label |
| --- | --- | --- | --- |
| Fake | live false, demo false | none | `provider_mode` `fake`. An empty result is valid. |
| Demo | live false, demo true | none | `provider_mode` `demo`. The checked-in seven-company catalog. |
| Live | live true, demo false, required credentials present | provider calls | `provider_mode` `live`. No fixture fallback. |

The mode is stored on `research_runs.provider_mode` by Alembic revision `0003_provider_mode`. Reads use the stored value. Rows created before that column default to `fake`, because the API did not previously persist a distinct demo mode.

## Providers

Contracts and the pages they came from are in [DATA_SOURCES.md](../DATA_SOURCES.md). Classifications for this implementation:

| Provider | Classification |
| --- | --- |
| Tavily search | IMPLEMENTED_AND_CONTRACT_TESTED. Mock-transport tests cover retries, timeouts, cancellation, and per-run budgets. |
| Direct page fetch | IMPLEMENTED_AND_CONTRACT_TESTED. Mock-transport tests cover pinning, robots, HTML text, and size limits. |
| Firecrawl scrape | IMPLEMENTED_AND_CONTRACT_TESTED, and off unless enabled. |
| Anthropic Messages | IMPLEMENTED_AND_CONTRACT_TESTED. Schema preparation is contract-tested with a mock response. |
| SAM.gov Opportunities | IMPLEMENTED_AND_CONTRACT_TESTED, and off unless enabled. Mock-transport tests keep `offset` at 0 per call. |

None is LIVE_VERIFIED. No paid or authenticated provider call was made for this quality gate.

## Safety

- Direct fetch dials the pinned address. See [adr/005-pinned-live-fetch.md](../adr/005-pinned-live-fetch.md).
- Robots denials do not fall through to Firecrawl.
- Live extraction requires a verbatim excerpt and also rejects a negated role, a sentence about a different company, an ambiguous role word, a cue that appears only inside the company name, and a prompt-injection sentence. A denial of U.S. presence on any page leaves the claim contradicted. A newer retrieval date does not overturn that. Closed or awarded procurement language does not stay a direct signal. These checks are deterministic. There is no model judge.
- The robots cache key is `scheme://host:port`. A missing `robots.txt` (HTTP 404) allows the page. A disallow, a redirect, HTTP 401/403, a non-200 response, an HTML body, or a failed robots request blocks the page. Those denials set `fallback_allowed` false and do not fall through to Firecrawl.
- Visible HTML is converted with the standard-library parser. `script`, `style`, `noscript`, and `template` content, including JSON-LD, is omitted. An unclosed skipped element drops the rest of the page.
- SAM.gov notices attach only to a company already found by search.
- Every provider attempt, including a retry and a cancelled attempt, consumes the run budget. A run cannot raise a limit above the approved ceiling. The smoke ceilings are lower than the ordinary research ceilings. Token counts and reported credits are stored when the provider returns them. Account dollar cost stays unknown. The published Tavily pay-as-you-go unit is recorded separately and is not treated as this account's rate.
- Qualification, weights, and the threshold of 60 stay in the industry pack. The model does not set the score.

## Live smoke

From `backend/`. These commands were not run against the network in this quality gate.

```bash
uv run python -m app.live_smoke
uv run python -m app.live_smoke check tavily
uv run python -m app.live_smoke check anthropic
uv run python -m app.live_smoke research
```

The default command prints credential presence, the selected model, enabled providers, smoke and ordinary ceilings, and published prices that were read from vendor pages. It prints `LIVE_SMOKE_PENDING` and returns 0 when `BUYERSCOUT_LIVE_SMOKE_APPROVED` is not exactly `yes`, or when live mode and the required credentials are not ready. It does not open a provider connection. When those conditions are met it prints `LIVE_SMOKE_AUTHORIZED` and the three next commands, and still does not call a provider.

`check tavily` and `check anthropic` are separate. Each places one request, with `max_attempts` 1. The Anthropic check asks only for `{ok: true}` and caps output at 64 tokens. The command prints attempt counts and reported usage. It does not print the response body. Missing approval or credentials print `LIVE_SMOKE_PENDING` and return 2.

`research` creates one PostgreSQL research run, then runs the existing workflow with the smoke ceilings: 2 searches, 2 results each, 1 page per company, 8 model calls, and 120 seconds. Companies come only from provider URLs. An empty shortlist with status `completed` or `completed_partial` returns 0 and prints `LIVE_SMOKE_RESEARCH_OK`. A failed run returns 1. Missing approval, credentials, or `BUYERSCOUT_DATABASE_URL` returns 2 and prints `LIVE_SMOKE_PENDING`.

## What was checked, and what was not

| Label | Meaning in this phase |
| --- | --- |
| Implemented | The adapter, workflow, and smoke commands exist and fail closed. |
| Contract-tested | Hand-authored responses exercise parsing, schema preparation, and error mapping. |
| Mock-transport verified | Tests inject httpx or direct-fetch transports. They prove budgets, cancellation, robots, pinning, and partial persistence. They do not prove a vendor accepted a request. |
| Live connectivity | Tavily basic search and the Anthropic `{ok: true}` check succeeded. Later research requests accepted the full company-extraction schema. Direct fetch retrieved public pages. |
| Not live-verified | Firecrawl and SAM.gov stayed disabled and were not called. Account dollar cost is unknown. Qualified buyer discovery was not demonstrated. |

## Tests

`backend/tests/test_live_providers.py`, `backend/tests/test_live_smoke.py`, and `backend/tests/test_live_multi_run.py` stay offline. CI remains credential-free. A network guard fails the test if it opens a socket.
