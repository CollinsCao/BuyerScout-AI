# ADR 004 — Verified U.S. market presence is a qualification gate

Status: Accepted on 2026-12-07
Related: [002-identity-and-scoring.md](002-identity-and-scoring.md)

## Context

Phase 5 gave missing, `not_found`, and contradicted U.S. presence a geographic-relevance score of 0. That score was not a qualification gate, so a company could clear the pack threshold and enter the qualified shortlist with unknown presence. [DATA_SOURCES.md](../DATA_SOURCES.md) already said a company needs evidenced U.S. presence. On 2026-12-07 the operator approved a product policy that makes verified presence mandatory and leaves the scoring weights and threshold unchanged.

## Decision

1. Verified U.S. market presence is mandatory for buyer qualification. The failed-gate text is exactly `verified U.S. market presence is required`.
2. Any stored presence other than `verified` fails that gate. Missing and unknown presence are stored as null, not as the string `unknown`, and they fail the gate. `not_found` and `contradicted` fail it as well.
3. A headquarters outside the United States does not fail the gate when verified evidence shows relevant U.S. commercial activity. Headquarters is not a stored field and is not a scoring input.
4. Unqualified and rejected companies stay in the run with their scores, evidence, and reasons. They are shown apart from the qualified shortlist.
5. Scoring weights and the qualification threshold stay where [ADR 002](002-identity-and-scoring.md) put them: in the industry pack. This decision does not change those numbers. Geographic relevance remains 0 unless presence is `verified`.
6. A competitor-only company is still `rejected`, and its failed-gate list is exactly `competitor-only`.

## Consequences

- A company can score at or above the threshold and remain `unqualified` because presence is not verified.
- The qualified shortlist can include a company headquartered outside the United States when U.S. commercial activity is verified.
- Changing a pack weight still changes the pack version and hash. It does not change this gate.

## Related documents

- [../PRD.md](../PRD.md)
- [../ARCHITECTURE.md](../ARCHITECTURE.md)
- [002-identity-and-scoring.md](002-identity-and-scoring.md)
