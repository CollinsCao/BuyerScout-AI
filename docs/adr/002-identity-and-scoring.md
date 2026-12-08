# ADR 002 — Company identity, evidence freshness, and configurable scoring

Status: Accepted on 2026-12-01
Supersedes: the primary-key and score-location details in [001-architecture.md](001-architecture.md)

## Context

Phase 0 used a registrable domain as the company identity when a domain existed, treated 14 days as the point at which evidence stopped being freshly verified, and wrote Smart Parking score weights as if they belonged to the ranking engine. Implementation review before Phase 1 separated those rules from the foundation work.

## Decision

1. A company has a stable internal id. `canonical_domain` and `alternative_domains` are attributes used for deterministic matching. They are not the primary key. `canonical_name`, `alternative_names`, and an optional `parent_company_id` are part of the same model.
2. Evidence stores `published_at`, `retrieved_at`, `last_verified_at`, an optional `expires_at`, and `freshness_policy`. The default policy id is `reverify_after_14_days`. Fourteen days is when a later run should look at the source again. It does not expire the evidence and it does not downgrade a verified claim by itself.
3. Scoring weights, component point values, signal caps, and the qualification threshold are fields in the versioned industry pack. The ranking engine reads the pack loaded for the run. The initial numbers stay in the pack. [003](003-home-appliances-and-phase-2.md) stores those same numbers in `home_appliances`. The engine does not hardcode an industry's weights.
4. Phase 9 remains the comprehensive evaluation report. Earlier phases add feature-level fixture checks when they introduce the behavior those checks cover.
5. Where the weights live is unchanged. Whether verified U.S. market presence is required for the qualified shortlist is decided in [004](004-us-market-presence-qualification.md).
6. None of this business behavior is implemented in Phase 1. Phase 1 only records the decision and builds the API foundation.

## Consequences

- Two companies can share no domain and still remain distinct rows until an exact normalized-name rule matches them.
- A renamed domain does not destroy the company id. The old domain can remain in `alternative_domains`.
- Changing a pack weight changes the pack version and hash, not the ranking module.
- Operators can see old evidence with its retrieval and verification timestamps after the re-verification date.

## Related documents

- [../ARCHITECTURE.md](../ARCHITECTURE.md)
- [../EVALUATION.md](../EVALUATION.md)
