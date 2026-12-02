# BuyerScout AI

BuyerScout AI is an autonomous B2B buyer-discovery and market-intelligence platform for international manufacturers. A user describes a product, a U.S. geography, buyer categories, and preferred company characteristics. The system discovers real U.S. companies from public sources, researches them, verifies evidence, classifies commercial roles, detects purchasing signals, and ranks qualified prospects.

The first industry is Smart Parking and Mobility Infrastructure. The core system is industry-agnostic. Industry knowledge lives in versioned configuration packs.

This repository is in **Phase 0: planning**. Application code is not implemented. The service cannot discover companies yet.

## Status

| Item | State |
| --- | --- |
| Phase | 0 complete, awaiting approval to start Phase 1 |
| Git | Not initialized |
| Runtime | Not installed in this repository |
| Live providers | Disabled by design until a later approved phase |
| Supported API runtime | Python 3.12 |

Planning date: 2026-12-01.

## Who it is for

An export sales, business-development, or market-intelligence user who needs a sourced shortlist of potential U.S. buyers and does not already have a company list.

## MVP outcome

After the live MVP (Roadmap Phases 1–8), one local research run can:

1. Accept a product description and targeting inputs.
2. Build a structured product profile and ideal customer profile.
3. Search approved public sources without a seed company list.
4. Persist real companies only when a retrieved URL supports them.
5. Classify each company into one or more commercial roles.
6. Attach evidence, separate verified facts from inferences, and record buying signals.
7. Rank companies with an explainable score.
8. Show the result in a dashboard and export CSV.

An empty result is a valid outcome. The system must not fill a shortlist with unsupported companies.

## Document map

| Document | Purpose |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Persistent instructions for implementation sessions |
| [docs/PRD.md](docs/PRD.md) | Product scope, requirements, and non-goals |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, contracts, models, and diagrams |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Milestones and acceptance criteria |
| [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) | Provider capabilities, assumptions, and limits |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Metric definitions and fixture-versus-live rules |
| [docs/SECURITY.md](docs/SECURITY.md) | Security, privacy, and cost controls |
| [docs/adr/001-architecture.md](docs/adr/001-architecture.md) | Architecture decision record |
| [docs/plans/phase-01-foundation.md](docs/plans/phase-01-foundation.md) | Phase 1 implementation plan |

## Architecture in brief

BuyerScout AI is a modular monolith. One FastAPI application hosts the HTTP API, one LangGraph workflow, provider adapters, and PostgreSQL persistence. Deterministic code handles validation, filtering, deduplication, scoring, and business rules. The LLM is used only for language understanding and structured extraction. Redis, Celery, pgvector, and AWS are deferred until a later decision record shows they are necessary.

The canonical design is [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The decision and the rejected alternatives are in [docs/adr/001-architecture.md](docs/adr/001-architecture.md).

## Local environment observed on 2026-12-01

These findings come from the Phase 0 inspection. Tool versions were not changed.

| Tool | Observation |
| --- | --- |
| Operating system | macOS Darwin 24.6.0, arm64 |
| Git | 2.50.1 available; this directory is not a repository |
| Python on `PATH` | 3.13.7 (`python3`). `python3.12` is not installed |
| pip | 25.2 via `python3 -m pip`; `pip` is not on `PATH` |
| Homebrew Python | `python3` and `python3.14` binaries exist; 3.12 was not present |
| Node.js | 24.14.0 |
| npm | 11.9.0 |
| Docker CLI | 29.8.0 |
| Docker Compose | v5.5.1 |
| Docker daemon | Not verified. A socket check was blocked in the inspection sandbox |
| ruff, mypy, pytest, alembic, psql, uv, poetry | Not on `PATH` |

Phase 1 must use Python 3.12 in CI and in the API container. The host 3.13 interpreter is not the project runtime.

## How to work in this repository

1. Read [AGENTS.md](AGENTS.md) and the active phase plan.
2. Stay inside the approved phase.
3. Use test-driven development.
4. Keep offline tests free of paid API calls.
5. Commit or push only when the user explicitly asks.

Phase 1 has a written plan and has not been started. There is no install or run command until that phase is approved and implemented.
