# Phase 5: Offline Company Research

Status: merged on 2026-12-06 as `8501c1c`.

## Goal

Run one offline research workflow that discovers companies only from provider URLs, resolves them by registrable domain, extracts evidence, and qualifies buyers with the industry pack's scoring configuration.

## What landed

- One LangGraph state machine in `backend/app/workflow/research.py`. Nodes are ordinary functions. The graph reuses the open `ProviderRun` and does not open another one.
- Registrable domains come from the publicsuffix.org snapshot `backend/app/workflow/public_suffix_list.dat`, version `2026-12-05_15-43-10_UTC`, commit `e371ced15b1b762f8665f8c7e966cf57f8eb9819`. The file is vendored. Runtime code does not download a replacement. ICANN and private sections are both applied. Reserved `.example` hosts use the default rule and stay distinct.
- Scoring reads weights and the qualification threshold from the industry pack. The point ladders in the architecture are scaled to those weights with integer arithmetic.
- Workflow writes use short transactions. Provider calls happen outside those transactions.
- The initial migration was not edited. This phase adds repository methods for profiles, search rows, and run completion. It does not add a schema revision.

## Boundaries

- No live Anthropic, Tavily, Firecrawl, or SAM.gov calls.
- No research HTTP API, CSV export, dashboard, email, or personal contacts.
- Fetched page text is untrusted. The extractor reads labeled fixture lines and does not execute page text.
- A search snippet cannot verify a claim.
- Missing evidence scores zero. Freshness id `reverify_after_14_days` does not expire evidence.
- The golden fixture is hand-authored. It is not a real-world discovery result and it is not an accuracy metric.

## Review interpretation

`no_new_domains` means the planned queries are used up. One empty or duplicate-only search does not stop the run while unused queries, the iteration cap, and the provider budget remain. `iterations_exhausted` applies when the iteration cap is reached and queries remain. Finishing the plan is `no_new_domains` because that check comes first.

`budget_exhausted` with no saved company is `failed`. With at least one saved company it is `completed_partial`.

A company without a registrable domain merges only with another domain-less company whose normalized name is exactly the same. Similar names and different domains stay separate. An IP address has no registrable domain.

The 600-second deadline is cooperative. A provider call that has already started is not preempted. Cancellation is an asyncio cancellation. It does not kill a thread, and it does not refund a provider attempt that already started.

Missing, `not_found`, and contradicted U.S. presence all score zero. At the Phase 5 review, missing presence was not a qualification gate. Phase 7 later made verified U.S. market presence mandatory. That decision is [ADR 004](../adr/004-us-market-presence-qualification.md). The sentences in this section describe the Phase 5 review.

Fixture extraction stays separate from a future live model. A negated phrase does not become a positive verified claim. There is no live LLM in this phase.

## Verification

Review checks on 2026-12-06, Python 3.12.16 and uv 0.13.10. The database was a temporary `postgres:16` container published only on `127.0.0.1:54332`, then removed.

| Check | Result |
| --- | --- |
| `uv run pytest` without a test database | 185 passed, 8 skipped |
| `uv run pytest` with loopback `buyerscout_test` | 193 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 34 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |
| `docker build -f backend/Dockerfile .` | Image `buyerscout-phase5:local` built; packaged snapshot version `2026-12-05_15-43-10_UTC` resolved `.example`, `.co.uk`, and `blogspot.com` |
| Golden fixture wall time | 0.0272 seconds |

The golden fixture time is a regression measurement for the offline fixture. It is not a field latency claim and it is not a discovery-accuracy metric.
