# ADR 003 — Home appliances as the first industry, and Phase 2 scope

Status: Accepted on 2026-12-02
Supersedes: the first-industry choice in [001-architecture.md](001-architecture.md) and the Phase 2 milestone in [../ROADMAP.md](../ROADMAP.md)

## Context

Phase 0 selected Smart Parking and Mobility Infrastructure as the first industry pack. The roadmap then assigned Phase 2 to persistence and that pack, and Phase 4 to product understanding. Before implementation, the product direction changed. The first users are still international manufacturers seeking qualified buyers in the United States. The first category set is home appliances and commercial kitchen equipment.

The approved Phase 2 work is product intelligence and ideal-customer-profile generation. It does not discover companies, call a paid model, or rank prospects.

## Decision

1. The first industry pack id is `home_appliances`. The core workflow stays industry-agnostic. A Smart Parking pack is not part of the MVP.
2. A company may have more than one commercial role. A manufacturer is not automatically a competitor. A retailer is not assumed to import goods. Those distinctions are pack descriptions and role ids, not Python branches.
3. Stable buyer and non-buyer role ids for this pack are `importer`, `distributor`, `wholesaler`, `retailer`, `private_label_brand`, `oem_odm_sourcing_buyer`, `foodservice_equipment_dealer`, `end_buyer`, `competitor`, and `unknown`. Only `competitor` and `unknown` are not buyer-compatible.
4. Product intelligence accepts an unstructured description and structured targeting preferences. It returns a product profile, an ideal customer profile, and a search plan. User-stated geography, roles, characteristics, and exclusions win over model output. Values the description does not support are omitted.
5. The LLM port is `complete_structured(task, schema, messages, timeout)`. Phase 2 ships a deterministic fake provider only. Live Anthropic remains a later phase. Offline responses are labeled `fake_provider` and are not live model analysis.
6. Scoring weights, point tables, and the qualification threshold stay in the pack. The initial weights remain 25, 20, 15, 15, 15, and 10, with qualification threshold 60. Phase 2 does not implement the ranking engine.
7. Persistence, migrations, company discovery, page fetch, and live providers stay in later phases. The pack file itself is configuration loaded at startup.

## Consequences

- Documents that named `smart_parking` as the first pack now name `home_appliances`.
- `POST /api/v1/product-intelligence` is the Phase 2 route. It does not create a research run and it does not change `/health` or `/ready`.
- A later live adapter must satisfy the same port. It must not be constructed while live mode is off.
- Changing a weight changes the pack version and hash, not a ranking module.

## Related documents

- [../ARCHITECTURE.md](../ARCHITECTURE.md)
- [../PRD.md](../PRD.md)
- [../ROADMAP.md](../ROADMAP.md)
- [../plans/phase-02-product-intelligence.md](../plans/phase-02-product-intelligence.md)
