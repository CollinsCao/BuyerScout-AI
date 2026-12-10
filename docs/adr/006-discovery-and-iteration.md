# Discovery sources, provisional identity, and bounded iteration

## Status

Accepted for Phase 8.1.

## Context

The first controlled live research run, `1f9d3eef-79bb-45d6-b618-ebeb1364361c`, finished `completed_partial` with zero qualified buyers. One search returned two trade-data pages. Their titles were stored as company names. Both page fetches failed, so company extraction never ran. The smoke configuration allowed two searches, but `max_iterations` was 1, so the second search never started. The checkpoint table existed and stayed empty.

## Decision

Search planning renders several commercial intents from the industry pack before role queries. The generic planner does not contain company names, buyer domains, or dishwasher-specific branches. Industry wording stays in the pack. Queries are deduplicated and ordered by intent. Executed queries store intent and rationale.

A search result is classified from its text. A directory, trade-data page, or market report is a discovery record, not a buyer. A supported organization name, including one written in ordinary commercial prose, can spend one later search on an official-website query. That search uses the existing search budget. A name the text does not support is discarded. A snippet cannot verify a qualification claim. A buyer candidate starts as provisional, named by its domain, until a retrieved page excerpt contains the canonical name. Older rows without that page support are `legacy_unknown`. Their scores and qualification stay unchanged.

Between iterations, deterministic feedback selects the next query from the batch. A supported name inserts one lead query. Market reports, directories, failed fetches, and insufficient qualification evidence each promote a different unused commercial intent from the pack and store the reason. Feedback does not call the LLM again. Ordinary budgets stay at 12 searches, 40 LLM calls, 3 iterations, and 600 seconds. The smoke configuration may use its two searches across two iterations. One company may request one distinct page URL under the smoke ceiling. Retries and redirects consume the existing fetch-attempt budget and do not open another page URL. Retries and lead searches share those budgets. Phase 8.2, recorded in [007-search-quality-and-evidence.md](007-search-quality-and-evidence.md), can refuse to start a lower-priority retry when another iteration still needs a fetch unit. A retry that has started is still not refunded.

A failed page fetch stores a sanitized category, HTTP status when the error has one, robots outcome, redirect outcome, attempt count, elapsed time, and whether it was retryable. Website access denial is not labeled as paid-provider authentication. The fetcher still enforces SSRF checks, DNS pinning, redirect validation, size limits, and `robots.txt`. A failed URL may be followed by another public URL for the same company only while the page budget remains. Firecrawl and SAM.gov stay disabled.

The workflow writes checkpoint rows of ids and counts. It does not store page bodies. Historical runs are not backfilled.

## Consequences

A trade-data publisher no longer becomes a zero-score company solely because search returned it. A useful second search can run inside the smoke budget. Fetch failures are visible without response headers or secrets. Older rows gain default columns and keep their stored evidence, scores, and status. The first live run remains a partial run with zero qualified buyers. These changes do not guarantee that a later live run will find a qualified buyer.

## Alternatives considered

Leaving the checkpoint table unused would have contradicted the architecture, which already required idempotent id checkpoints. Raising ordinary production budgets would have hidden a planning problem. A domain blacklist would have been a one-off exception rather than a source classification. Using another LLM call to rewrite queries would have spent the Anthropic budget on a decision the text already supports.
