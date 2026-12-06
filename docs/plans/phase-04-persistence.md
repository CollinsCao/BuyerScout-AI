# Phase 4 — Persistence

Status: Implemented on 2026-12-04. Awaiting review. Do not start company discovery.
Last updated: 2026-12-04.

Roadmap: [../ROADMAP.md](../ROADMAP.md). This phase adds the database described in [../ARCHITECTURE.md](../ARCHITECTURE.md). It does not discover companies or rank them.

## Goal

Store research runs, companies, evidence, claims, roles, and buying signals in PostgreSQL with the identifiers, provenance, and integrity rules already decided.

## In scope

- SQLAlchemy 2 models and the Alembic revision `0001_initial`.
- A `ResearchStore` used inside `transaction`, which commits on success and rolls back when the body raises.
- Integer score components. The normalized score is `score_earned / score_applicable`.
- Pack id, version, and content hash on each run.
- Integration tests that run only against loopback databases named `buyerscout_test` or `buyerscout_migration_test`.

## Out of scope

Company discovery, LangGraph, ranking, live providers, the research-run HTTP API, CSV export, the frontend, and a public deployment.

## Repository

`transaction(factory)` opens a session, yields a `ResearchStore`, commits, and rolls back on any exception.

`ResearchStore` creates and reads runs, creates companies, adds evidence, claims, roles, and buying signals, and saves the per-run qualification row. Product profiles, ideal customer profiles, search rows, checkpoints, and public contacts are in the schema for the documented model. This phase has no workflow that writes them.

A verified claim must cite evidence from the same company and run, and that evidence cannot be a search snippet. A direct buying signal requires a source date. Role ids are plain identifiers. The store does not compare them with an industry pack.

## Verification

From `backend/` on 2026-12-04, Python 3.12.16 and uv 0.13.10. The integration database was a new PostgreSQL 16 container published only on `127.0.0.1:54331`, database `buyerscout_test`. It was not the Compose database and not another project's database.

| Command | Result |
| --- | --- |
| `uv sync --locked` | Resolved 42 packages and checked 40 |
| `uv run pytest` without a test database URL | 163 passed, 7 skipped |
| `uv run pytest` with `BUYERSCOUT_TEST_DATABASE_URL` | 170 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | No issues in 29 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |

The skipped tests are the PostgreSQL integration tests. A run score cannot store a negative component or an earned total above the applicable maximum. Role and signal evidence must belong to the same company and run as the claim path. Concurrent inserts of one canonical domain leave a single company.

The API still starts without `BUYERSCOUT_DATABASE_URL`. It does not open a connection or run a migration during startup. Apply revision `0001_initial` with Alembic only against the database you intend to migrate.
