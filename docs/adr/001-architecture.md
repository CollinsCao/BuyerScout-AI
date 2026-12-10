# ADR 001 — Modular monolith and explicit research workflow

Status: Accepted for planning on 2026-12-01. The first-industry choice is superseded by [003-home-appliances-and-phase-2.md](003-home-appliances-and-phase-2.md).
Scope: Phase 0 baseline. Implementation must follow this decision until a later ADR supersedes it.

## Context

BuyerScout AI must discover U.S. buyers without a seed list, keep evidence for material claims, classify commercial roles, and rank prospects. The first industry is Smart Parking. Later industries must reuse the same system. The project is a production-oriented portfolio, with one primary developer, and it needs a path that can be tested offline.

The team considered a microservice split, a multi-agent swarm, a queue and cache in the first release, and vector similarity as the first deduplication method.

## Decision

1. Build one modular monolith. FastAPI, the LangGraph workflow, provider adapters, and SQLAlchemy persistence run in one API process. PostgreSQL is the only required data store.
2. Use one explicit workflow graph with typed state. Nodes call deterministic services or a single LLM port. Do not add autonomous agent-to-agent delegation.
3. Put industry language in versioned packs. The Smart Parking pack is data. The workflow code reads the generic schema.
4. Put Tavily, Firecrawl, SAM.gov, public-page fetch, and Anthropic behind ports. Tests use fakes. Live adapters stay off unless configuration enables them.
5. Resolve entities deterministically: registrable domain first, exact normalized name only when a domain is absent. [002](002-identity-and-scoring.md) keeps that match order and makes the primary key an internal id.
6. Score and qualify in deterministic code from stored evidence. The LLM may propose structured facts. It does not assign the final score. [002](002-identity-and-scoring.md) places weights and thresholds in the industry pack.
7. Persist workflow progress in PostgreSQL after each node. The persisted rows are the source of truth. An in-process graph may keep memory only for the active run.
8. Defer Redis, Celery, pgvector, semantic matching, and AWS until a measured bottleneck or a product requirement justifies a new ADR.
9. Target Python 3.12 even though the current development machine has Python 3.13.7 and a Homebrew 3.14 binary.

## Why this is enough

The hard product problems are evidence integrity, source control, and an explainable buyer decision. A single process can host those concerns with typed modules and still be understood end to end. A queue, a vector index, or a service split would add failure modes before the discovery loop has proved itself on fixtures.

LangGraph is limited to workflow state and transitions. That gives a visible run graph. Persisted checkpoints record ids and counts for the active run. They do not resume a run after a restart, and they are not a second orchestration platform.

Deterministic deduplication and scoring keep tests reproducible. The same fixtures must yield the same ranking without a model call.

## Alternatives considered

| Alternative | Why it was not selected |
| --- | --- |
| Microservices per discovery, research, and scoring | Premature operational cost. The boundaries are still module boundaries inside one process. |
| Multi-agent collaboration | Role assignment and scoring need stable contracts more than negotiation between agents. |
| Celery and Redis from Phase 1 | One in-process run with persisted checkpoints covers the MVP volume of one local operator. |
| pgvector and embedding dedup first | Domain normalization solves the common duplicate case and is explainable. Fuzzy matching can hide mistakes. |
| SQLite for the application database | PostgreSQL is the intended store, and the persistence design should not grow a second dialect. |
| Switching the runtime to Python 3.13 because it is installed | The project standard is 3.12. CI and the API image should match that standard instead of the host default. |

## Consequences

- A research run executes inside the API process. The run budgets bound that work. A later ADR can introduce a worker process if runs must survive an API restart as a supported operator feature.
- Cross-run cache consistency is limited to row uniqueness and the evidence freshness window.
- Semantic duplicates with different domains remain possible and are measured by the evaluation harness rather than guessed away.
- Contributors add a provider by implementing a port and a fake before adding a live client.

## Revisit when

- A run must continue after an API process restart as a supported operator feature.
- Deterministic dedup leaves a measured residual duplicate rate that blocks the product.
- Provider latency or rate limits require a queue to smooth bursts.
- Deployment leaves a single machine.

## Related documents

- [../ARCHITECTURE.md](../ARCHITECTURE.md)
- [../ROADMAP.md](../ROADMAP.md)
- [../SECURITY.md](../SECURITY.md)
