# Phase 5: Offline Company Research

Status: implemented on 2026-12-06. Awaiting review. Not merged.

## Goal

Run one offline research workflow that discovers companies only from provider URLs, resolves them by registrable domain, extracts evidence, and qualifies buyers with the industry pack's scoring configuration.

## What landed

- One LangGraph state machine in `backend/app/workflow/research.py`. Nodes are ordinary functions. The graph reuses the open `ProviderRun` and does not open another one.
- Registrable domains come from a checked-in public-suffix snapshot. Tests do not download a suffix list.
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

## Verification

Local checks on 2026-12-06, Python 3.12.16 and uv 0.13.10:

| Check | Result |
| --- | --- |
| `uv sync --locked` | Resolved 68 packages and checked 65 |
| `uv run pytest` without a test database | 179 passed, 8 skipped |
| `uv run pytest` with loopback `buyerscout_test` | 187 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success, 34 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |
| `docker build -f backend/Dockerfile .` | Image built; registrable-domain import succeeded |
| Golden fixture wall time | 0.0177 seconds |

The golden fixture time is a regression measurement for the offline fixture. It is not a field latency claim.
