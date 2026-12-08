# Phase 8: Live providers

Status: implemented and contract-tested on 2026-12-08. Not live-verified. Do not start Phase 9.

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
| Tavily search | IMPLEMENTED_AND_CONTRACT_TESTED |
| Direct page fetch | IMPLEMENTED_AND_CONTRACT_TESTED |
| Firecrawl scrape | IMPLEMENTED_AND_CONTRACT_TESTED, and off unless enabled |
| Anthropic Messages | IMPLEMENTED_AND_CONTRACT_TESTED |
| SAM.gov Opportunities | IMPLEMENTED_AND_CONTRACT_TESTED, and off unless enabled |

None is LIVE_VERIFIED. The implementation session did not call a paid API.

## Safety

- Direct fetch dials the pinned address. See [adr/005-pinned-live-fetch.md](../adr/005-pinned-live-fetch.md).
- Robots denials do not fall through to Firecrawl.
- Live extraction keeps a fact only when its excerpt is in the retrieved page. Prompt-injection phrases do not verify a claim.
- SAM.gov notices attach only to a company already found by search.
- Budgets are unchanged. Dollar cost stays unknown. Tokens and reported credits are stored only when the provider returns them.
- Qualification, weights, and the threshold of 60 stay in the industry pack. The model does not set the score.

## Live smoke

From `backend/`:

```bash
uv run python -m app.live_smoke
```

Without live mode, credentials, and `BUYERSCOUT_LIVE_SMOKE_APPROVED=yes`, the command prints the scenario, credential presence, request ceilings, `estimated_max_cost_usd: unknown`, and `LIVE_SMOKE_PENDING`. It does not open a provider connection. The approved execution path raises rather than placing a call from this implementation.

## Tests

`backend/tests/test_live_providers.py` uses hand-authored responses. Those responses are not recorded live traffic. CI remains credential-free.
