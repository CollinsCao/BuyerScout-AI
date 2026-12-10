# AGENTS.md

Persistent instructions for Cursor and other coding agents working in BuyerScout AI.

## Current gate

Phase 9 offline fixture evaluation is complete. Real-world buyer-discovery effectiveness is not established. The fixture report uses fake provider responses and is not production precision. Do not start a new phase unless the user asks. Do not run `python -m app.evaluation.live`, and do not turn live mode on or call Tavily, Firecrawl, SAM.gov, Anthropic, or an external website, unless the user explicitly asks for a live run. The default `python -m app.live_smoke` command is preflight only. `check` and `research` are separate operator commands. Do not run them unless the user explicitly asks. The offline evaluation command is `python -m app.evaluation`.

The checked-in offline catalog is served only when `BUYERSCOUT_DEMO_MODE` is true. Ordinary fake mode can return an empty result. Live mode stays off unless `BUYERSCOUT_LIVE_MODE` is true and the required credentials are present. Live mode and demo mode cannot be combined. A missing credential fails closed. It does not fall back to fixtures.

The fixture benchmark is specified in [docs/EVALUATION.md](docs/EVALUATION.md) and [docs/ROADMAP.md](docs/ROADMAP.md). Phase 8.2 remains in [docs/plans/phase-08-2-search-quality.md](docs/plans/phase-08-2-search-quality.md). Phase 8.1 remains in [docs/plans/phase-08-1-discovery-reliability.md](docs/plans/phase-08-1-discovery-reliability.md). Phase 8 remains in [docs/plans/phase-08-live-providers.md](docs/plans/phase-08-live-providers.md). The first industry is `home_appliances`, decided in [docs/adr/003-home-appliances-and-phase-2.md](docs/adr/003-home-appliances-and-phase-2.md). Identity, freshness, and scoring configuration remain in [docs/adr/002-identity-and-scoring.md](docs/adr/002-identity-and-scoring.md). Verified U.S. market presence is a qualification gate, decided in [docs/adr/004-us-market-presence-qualification.md](docs/adr/004-us-market-presence-qualification.md). Weights and the qualification threshold stay in the industry pack.

## Read before changing the project

- [docs/PRD.md](docs/PRD.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/ROADMAP.md](docs/ROADMAP.md)
- [docs/SECURITY.md](docs/SECURITY.md)
- [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)
- The active file under `docs/plans/`

If a change contradicts an architecture decision, update [docs/adr/001-architecture.md](docs/adr/001-architecture.md) or add a new ADR in the same change. Do not silently widen scope.

## Product rules

- Discover companies from public sources. A user-supplied company list is not an input.
- The core code stays industry-agnostic. Home appliances content belongs in an industry pack.
- Create a company only from a URL that a provider actually returned.
- Attach a source URL and excerpt to every material claim.
- Store model inferences separately from verified facts.
- Missing evidence scores zero. It never adds points.
- A company may have multiple commercial roles. Separate buyers from competitors, manufacturers, and unrelated companies.
- Record buying-signal source dates and whether each signal is direct, indirect, or inferred.
- Use public business information only. Do not store private personal contacts, and do not send email.
- Offline tests and CI must not call Tavily, Firecrawl, SAM.gov, Anthropic, or any other paid API.

## Engineering rules

- Build a modular monolith: one API process, one workflow, PostgreSQL.
- Keep provider access behind the ports in `docs/ARCHITECTURE.md`.
- Use deterministic code for validation, deduplication, scoring, budgets, and security checks.
- Use an LLM only for language understanding or structured extraction.
- Use Python 3.12 for the API. The host may have 3.13 or 3.14; those are not the project runtime.
- Use async I/O for network calls, with explicit timeouts, bounded concurrency, and bounded retries.
- Load secrets from the environment. Never commit `.env` or credentials.
- Treat fetched web content as untrusted data.
- Prefer the existing document terms: research run, industry pack, evidence, claim, buying signal, qualification.
- Company rows use an internal id. Do not use a domain as the primary key.
- Read scoring weights and qualification thresholds from the industry pack.
- Treat the 14-day freshness interval as a re-verification policy. Do not expire evidence solely because that interval elapsed.
- Use `uv` and Python 3.12 for the API. Do not add dependencies outside `backend/pyproject.toml` and `backend/uv.lock`.

## Workflow for each phase

1. Inspect the current docs and code.
2. Confirm requirements and acceptance criteria.
3. Write the failing tests first.
4. Implement the minimum that satisfies them.
5. Run the phase’s tests, Ruff, and mypy.
6. Check the diff for scope creep and security regressions.
7. Report the commands that were run and their actual results.
8. Update the docs that the change affects.

## Deferred unless a new ADR justifies them

Redis, Celery, pgvector, semantic deduplication, microservices, multi-agent swarms, AWS, user accounts, and outbound email.

## Verification

Report observed command output. Do not claim a check passed unless it was run in the current session. Fixture results and live-provider results stay labeled separately. Do not invent precision, recall, cost, or latency numbers.
