# BuyerScout AI — Product Requirements

Status: Phase 2 product direction accepted.
Last updated: 2026-12-02.

Canonical design details live in [ARCHITECTURE.md](ARCHITECTURE.md). This document defines what the product must do.

## Problem

International manufacturers need U.S. buyers for a specific product. Building that list by hand is slow, and generic company databases do not explain why a company is a buyer, a distributor, a competitor, or an unrelated match. BuyerScout AI researches public information and returns a sourced, ranked shortlist.

## Users

The MVP serves one local operator at a time. The operator is a market-research or export-sales user working on behalf of a manufacturer. The product does not include accounts, teams, or billing.

## First industry

The first industry pack is `home_appliances` (Home Appliances and Commercial Kitchen Equipment). See [adr/003-home-appliances-and-phase-2.md](adr/003-home-appliances-and-phase-2.md).

Example products:

- Residential dishwashers
- Commercial dishwashers
- Refrigerators
- Range hoods
- Water filtration equipment
- Commercial kitchen equipment

Commercial roles:

| Role id | Label | Buyer-compatible |
| --- | --- | --- |
| `importer` | Importer | Yes |
| `distributor` | Distributor | Yes |
| `wholesaler` | Wholesaler | Yes |
| `retailer` | Retailer | Yes |
| `private_label_brand` | Private-label brand | Yes |
| `oem_odm_sourcing_buyer` | OEM/ODM sourcing buyer | Yes |
| `foodservice_equipment_dealer` | Foodservice equipment dealer | Yes |
| `end_buyer` | End buyer | Yes |
| `competitor` | Competitor | No |
| `unknown` | Unknown | No |

A company may carry more than one role. A manufacturer is not automatically a competitor. A retailer is not assumed to import goods. Future packs may define different role ids. The workflow loads roles from the pack.

Future industries, not part of the MVP packs: Smart Parking, HVAC, Building Automation, Access Control, EV Charging Infrastructure, and Commercial Lighting.

## MVP scope

The live MVP is Roadmap Phases 1–8. It includes:

- One local web application and one API.
- One industry pack, Home Appliances and Commercial Kitchen Equipment, loaded through a generic schema.
- Product understanding and ideal customer profile generation.
- Query generation and iterative public discovery with no seed list.
- Company research, evidence storage, role classification, signal detection, deterministic deduplication, and explainable ranking.
- A results dashboard and CSV export.
- Live access to the approved providers only when the operator explicitly enables it.

Phase 5 accepts the research loop on checked-in fixtures with no network access. Phase 7 is the local dashboard demo, and it runs that same fixture mode. Fixture output is a development and evaluation result. It is not the product claim of discovering real companies.

## Non-goals

- A chatbot or an open-ended research assistant.
- Uploading or requiring a starting list of companies.
- Semantic or probabilistic entity resolution.
- Redis, Celery, pgvector, microservices, and AWS deployment.
- User authentication, multi-tenancy, and billing.
- Automated email, CRM writeback, and outreach sequences.
- Collection of named individuals’ private emails, direct phone numbers, or social profiles.
- Bypassing login walls, paywalls, or anti-bot controls.
- State and local procurement coverage beyond what an approved public page happens to contain.
- A hardcoded list of competitor brand names.
- Published accuracy or cost claims before the evaluation harness has been run on a labeled set.

## User journeys

1. **Create a run.** The operator submits a product description of 20 to 5,000 characters, United States as the country, optional regions, optional buyer categories, and optional structured company characteristics. The API returns a research-run id immediately.
2. **Watch progress.** The operator polls the run until it reaches a terminal status.
3. **Review a company.** The operator opens a company and sees roles, score breakdown, claims, evidence URLs, and buying signals.
4. **Export.** The operator downloads CSV for a finished run.
5. **Empty shortlist.** If public evidence does not support any qualified buyer, the run completes with zero qualified companies and a stop reason.

## Functional requirements

| ID | Requirement |
| --- | --- |
| FR-1 | Convert a product description into structured attributes, use cases, target industries, and commercial requirements. |
| FR-2 | Generate an ideal customer profile containing buyer categories, geography, industries, company characteristics, search keywords, and exclusion criteria. |
| FR-3 | Generate search queries from the profile and the active industry pack. |
| FR-4 | Discover companies from approved public sources without a seed list. |
| FR-5 | Run another search iteration when the qualified count is below the target and budget remains. Exclude domains already found. |
| FR-6 | Store the company name, official website, U.S. presence, description, geographic coverage, products and services, roles, product relevance, public business contact channels, and evidence sources. |
| FR-7 | Support every material claim with a retrieved source URL and an excerpt from that source. |
| FR-8 | Label each claim and role as verified or inferred. Preserve contradicted and unverified states. |
| FR-9 | Discard a company, URL, contact, procurement event, or purchasing intention that was not present in retrieved provider data. |
| FR-10 | Deduplicate within and across sources by registrable domain, then by an exact normalized name only when no domain exists. |
| FR-11 | Assign every applicable role from the industry pack instead of forcing a single label. |
| FR-12 | Keep buyer-compatible roles distinct from `competitor` and `unknown`. A competitor-only company is rejected. |
| FR-13 | Produce an explainable score from the rubric in [ARCHITECTURE.md](ARCHITECTURE.md). |
| FR-14 | Give missing evidence a zero contribution. Do not award points for unknown attributes. |
| FR-15 | Store buying signals with type, directness, strength, source date when available, and evidence. |
| FR-16 | Show qualified and unqualified companies, scores, roles, evidence, and signals in a dashboard. |
| FR-17 | Export the run’s companies to CSV, including the score breakdown and evidence URLs. |
| FR-18 | Ship a home appliances industry pack that satisfies the generic pack schema. |
| FR-19 | Keep industry nouns, roles, keywords, exclusions, and characteristic ids in configuration. |
| FR-20 | Accept a run that names no companies and still attempt discovery. |

## Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-1 | One deployable API process and one PostgreSQL database. |
| NFR-2 | Async network I/O with bounded fetch and LLM concurrency. |
| NFR-3 | Explicit timeouts, a capped retry policy, and rate-limit handling. |
| NFR-4 | Structured JSON logs with the research-run id and no secrets. |
| NFR-5 | Persist run state so a finished run can be reloaded after a restart. |
| NFR-6 | Read credentials from the environment. Provide `.env.example` and ignore `.env`. |
| NFR-7 | Apply the SSRF, fetch, and prompt-injection controls in [SECURITY.md](SECURITY.md). |
| NFR-8 | Default tests and CI run with live providers disabled and no provider credentials. |
| NFR-9 | Make fixture evaluations repeatable from checked-in data and a recorded pack hash. |
| NFR-10 | Type the public contracts with Pydantic v2 and check the Python package with mypy. |
| NFR-11 | Make run creation idempotent when the client sends an idempotency key, and avoid refetching an unchanged page inside the freshness window. |
| NFR-12 | Restrict stored contacts to public business channels. |

## Scoring policy

The operator-facing score is a normalized 0–100 value with a component breakdown. Weights, point tables, and the qualification threshold live in the versioned industry pack. The ranking engine reads that pack. The initial weights are documented in [ARCHITECTURE.md](ARCHITECTURE.md#10-scoring) and are stored in the home appliances pack. The ranking engine is not implemented in Phase 2. A company is qualified only when every qualification gate passes. The dashboard defaults to qualified companies first and still exposes the other researched companies with the reasons they failed a gate.

Verified U.S. market presence is one of those gates. Unknown, missing, or contradicted presence keeps the company off the qualified shortlist. The score, evidence, and rejection reason stay stored and visible. A company headquartered outside the United States remains eligible when verified evidence shows relevant U.S. commercial activity. This rule does not change the pack weights or the qualification threshold. [adr/004-us-market-presence-qualification.md](adr/004-us-market-presence-qualification.md) records the decision.

## Integrity policy

- Search snippets may justify discovery. They do not verify a material claim.
- U.S. presence is `verified`, `not_found`, or `contradicted`. It never defaults to verified. Missing and unknown presence stay unset.
- Qualification requires `verified` U.S. market presence. A foreign headquarters does not replace that evidence and does not block a company that has it.
- Free-text operator notes may guide query wording. They never add score points.
- Industry-pack keywords are search hints, not evidence about a company.
- A model-proposed URL is kept only when it is a member of the URLs retrieved for that run.

## MVP acceptance

The live MVP is accepted when every acceptance criterion in Roadmap Phases 1–8 has been executed and recorded. Those criteria are integrity and behavior gates. They are not numerical claims about precision, recall, or cost. Those measurements are defined in [EVALUATION.md](EVALUATION.md) and are reported only after Phase 9 runs them.

## Open product questions

- Which Claude model name will be current when Phase 8 starts. The setting stays explicit; Phase 0 does not pin a model.
- Whether the operator wants state-level coverage strong enough to add a state or local procurement source after the MVP.
- Whether a future source needs a non-null `expires_at`. The default policy re-checks evidence after 14 days and does not expire it.
