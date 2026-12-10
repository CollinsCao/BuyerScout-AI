# BuyerScout AI — Architecture

Status: Phase 8 live-provider engineering is validated. Real-world buyer-discovery effectiveness is not established. Firecrawl and SAM.gov remain disabled and were not called.
Last updated: 2026-12-09.
Decision record: [adr/001-architecture.md](adr/001-architecture.md).

This document is the single source for data contracts, score weights, budgets, and API shapes. Other documents point here instead of restating those tables.

## 1. System context

```mermaid
flowchart LR
  operator[Local operator]
  web[Next.js dashboard]
  api[BuyerScout API monolith]
  db[(PostgreSQL)]
  search[Search provider]
  render[Rendered-page provider]
  procurement[Federal procurement provider]
  llm[LLM provider]
  webPages[Public company websites]

  operator --> web
  web --> api
  api --> db
  api --> search
  api --> render
  api --> procurement
  api --> llm
  api --> webPages
```

The operator uses a local dashboard. The API is the only component that talks to external providers and to the database. Provider names and current capability limits are in [DATA_SOURCES.md](DATA_SOURCES.md).

## 2. Containers

One repository produces two local processes in the live MVP:

| Process | Responsibility | Introduced |
| --- | --- | --- |
| `buyerscout-api` | HTTP, workflow, provider ports, persistence | Phase 1 skeleton, behavior in later phases |
| `buyerscout-web` | Run form, progress, company review, CSV download | Phase 7 |
| PostgreSQL 16 | System of record | Compose file in Phase 1, schema in Phase 2 |

There is no message bus, cache, or vector database in this baseline.

```mermaid
flowchart TB
  subgraph apiProcess[buyerscout-api]
    http[HTTP layer]
    workflow[Research workflow]
    domain[Domain services]
    ports[Provider ports]
    store[Persistence]
    packs[Industry pack loader]
  end
  http --> workflow
  workflow --> domain
  workflow --> ports
  workflow --> store
  workflow --> packs
  domain --> store
```

Module rules:

- `api` validates HTTP and maps domain objects to responses. It does not score companies.
- `workflows` orders steps and enforces budgets. It does not embed provider SDKs.
- `domain` owns deduplication, qualification, URL policy, and the ranking engine. The engine reads weights and thresholds from the active industry pack.
- `providers` implements ports. Live adapters are constructed only when live mode is enabled.
- `persistence` owns SQLAlchemy models and transactions.
- `industry` loads and validates packs. It does not special-case `home_appliances` in Python.

## 3. Repository layout

Target layout at the end of the live MVP:

```text
BuyerScout AI/
  AGENTS.md
  README.md
  docker-compose.yml
  .env.example
  .github/workflows/ci.yml
  backend/
    Dockerfile
    pyproject.toml
    uv.lock
    app/
      main.py
      api/
      core/
      domain/
      workflows/
      providers/
      persistence/
      industry/
    tests/
  frontend/
  config/industries/home_appliances.yaml
  docs/
```

Phase 1 creates `backend/app` with `main.py`, `api/`, and `core/` only. Later phases add domain, workflow, provider, and persistence modules under that package. Phase 1 does not add `frontend/`, industry packs, provider clients, or workflow nodes.

Python packaging lives in `backend/`. The API module path is `app.main:app`. The service name is `buyerscout-api`. Dependencies are locked with `uv.lock`.

## 4. Research data flow

```mermaid
flowchart TD
  input[Run input] --> product[Product profile]
  product --> icp[Ideal customer profile]
  icp --> queries[Search queries]
  queries --> results[Provider results]
  results --> candidates[Candidates with retrieved URLs]
  candidates --> dedup[Deterministic resolution]
  dedup --> fetch[Bounded page and procurement fetch]
  fetch --> claims[Claims, roles, and signals]
  claims --> verify[Evidence checks]
  verify --> score[Deterministic score]
  score --> decision{Budget and target}
  decision -->|continue| queries
  decision -->|stop| persist[Persisted ranked run]
```

Each arrow persists ids before the next node runs. A node may read page text from the evidence store. Checkpoints store ids and hashes, not full page bodies.

## 5. Workflow

The workflow is one LangGraph state machine. Nodes are ordinary functions with explicit inputs. A node either calls deterministic code or one named LLM task. The offline implementation lives in `backend/app/workflow/` and reuses the open `ProviderRun` for every search, fetch, and LLM call.

| Order | Node | Implementation |
| --- | --- | --- |
| 1 | `interpret_product` | LLM task, schema-validated |
| 2 | `build_icp` | LLM task constrained by the industry pack, then schema validation |
| 3 | `plan_queries` | Pack templates for several commercial intents, then LLM drafts; code drops empty, duplicate, and off-intent queries |
| 4 | `search` | `SearchProvider`. Text classification separates a publisher from a buyer candidate |
| 5 | `extract_candidates` | LLM extraction; code keeps only candidates whose URL is in the search results |
| 6 | `resolve_entities` | Deterministic. A discovery or report publisher is not a company |
| 7 | `fetch_sources` | `PageFetchProvider` and, when relevant, `ProcurementProvider` |
| 8 | `extract_company` | LLM extraction bound to fetched documents |
| 9 | `verify_evidence` | Deterministic integrity checks |
| 10 | `classify_roles` | LLM proposes roles from the pack enum; code drops unknown ids and unsupported labels |
| 11 | `extract_signals` | Procurement mapping plus LLM extraction; code assigns directness |
| 12 | `score_companies` | Deterministic rubric |
| 13 | `decide_iteration` | Deterministic stop rules |
| 14 | `persist_results` | Transactional write |

LLM task names are fixed: `interpret_product`, `build_icp`, `plan_queries`, `extract_candidates`, `extract_company`, `classify_roles`, `extract_signals`.

### Stop reasons and terminal status

| Stop reason | Terminal status |
| --- | --- |
| `target_met` | `completed` |
| `no_new_domains` | `completed` |
| `iterations_exhausted` | `completed` when no provider error is outstanding; otherwise `completed_partial` |
| `budget_exhausted` | `completed_partial` when any company was saved; otherwise `failed` |
| `provider_failure` | `completed_partial` when any company was saved; otherwise `failed` |
| `cancelled` | `cancelled` |
| Invalid product or pack output | `failed` |

`completed` with zero companies is valid. The workflow must not create filler companies.

After a search, deterministic code chooses the next query from what that batch returned. A supported organization name with no buyer website inserts one lead-resolution query. A batch of only market reports, only directories, failed page fetches, or insufficient qualification evidence promotes a different unused commercial intent from the pack and records why. The inserted or promoted query uses the same search budget. An equivalent query is not repeated. The ordinary ceilings stay 12 searches, 40 LLM calls, 3 iterations, and 600 seconds. The smoke configuration uses its 2-search budget across at most 2 iterations. Refinement does not add an LLM call.

### Source class and identity

A search result is classified from its title and snippet as `potential_buyer_website`, `discovery_source`, `contextual_source`, `irrelevant_source`, or `unknown_source`. The class is not a domain blacklist. Market outlooks, market-size forecasts, industry statistics, and product roundups are contextual. A discovery, contextual, or irrelevant publisher is stored as a discovery record. It is not a company. An unknown source can still be fetched, after a likely commercial page. A named lead is stored only when the text supports an organization name. A fused list marker is a provisional normalization, and a product-category phrase is not an organization. The original snippet is kept. Resolving a supported lead spends a search. A snippet never verifies a claim.

`unknown_source` and `potential_buyer_website` can become a provisional company. The provisional name is the registrable domain, or `Unconfirmed organization` when there is no domain. The search title is not a verified name. `identity_status` becomes `confirmed` only after a retrieved page excerpt contains the canonical name. A supported organization name is a multi-word name with a commercial suffix, or an explicit lead label, written in the source text. Instruction text and a single ambiguous token do not name a company. `legacy_unknown` is an older row whose stored name is not supported by a retrieved page. Scores, evidence, qualification, and the run outcome stay as they were.

## 6. Agent state

The graph state is a typed object. Fields are ids and small structures. Raw page text stays in the evidence store.

| Field | Meaning |
| --- | --- |
| `run_id` | Research run id |
| `industry_id` | Pack id, initially `home_appliances` |
| `pack_hash` | Hash of the pack used for the run |
| `user_input` | Validated run request |
| `product_profile_id` | Stored profile, empty until node 1 succeeds |
| `icp_id` | Stored profile, empty until node 2 succeeds |
| `iteration` | Starts at 1 |
| `query_ids` | Queries issued so far |
| `result_ids` | Search results retained |
| `candidate_ids` | URL-backed candidates |
| `company_ids` | Resolved companies touched by this run |
| `discarded` | Rejection records with a machine-readable reason |
| `budgets` | Copy of the effective limits and remaining counters |
| `usage` | Search calls, fetches, LLM calls, bytes, and token counts when the provider returns them |
| `errors` | Structured errors that did not abort the process |
| `stop_reason` | Empty until `decide_iteration` finishes |

LLM output is accepted only when it validates against the task schema. A schema failure increments `usage` and is retried once. A second failure records `llm_schema_invalid` and the node discards that item or fails the run if the item is the product profile or ICP.

## 7. Core data models

Identifiers are UUIDs. Timestamps are timezone-aware UTC.

Phase 4 stores this model in PostgreSQL. A company id is allocated by the application and is not a domain. `run_companies.score_earned` and `score_applicable` are integers; their ratio is the unrounded normalized score. The persistence code does not branch on an industry and does not rank or discover companies.

### Research run

`industry_id`, `industry_pack_version`, `industry_pack_hash`, `status`, `input`, `stop_reason`, `error_code`, `budgets`, `usage`, `created_at`, `started_at`, `finished_at`.

`status`: `queued`, `running`, `completed`, `completed_partial`, `failed`, `cancelled`.

### Product profile

One row per run. Schema version, attributes, use cases, target industries, commercial requirements, and provenance.

### Ideal customer profile

One row per run. Buyer categories, geography, industries, characteristics, keywords, exclusion criteria, and provenance.

### Search query and result

A query belongs to a run and an iteration. A result stores title, URL, snippet, rank, provider, and retrieval time. A snippet is discovery context, not verifying evidence.

### Company

The primary key is a stable internal id. A website domain is not the primary key.

Fields: `id`, `canonical_name`, `canonical_domain`, `alternative_names`, `alternative_domains`, `parent_company_id`, `website_url`, `us_presence`, `description`, `geographies`, `products_and_services`, `created_at`, `updated_at`.

`canonical_domain` and each alternative domain store a registrable domain when one is known. `parent_company_id` is an optional reference to another company id. The MVP does not infer a parent without evidence.

`us_presence`: `verified`, `not_found`, `contradicted`.

### Run-company

The per-run view: qualification, normalized score, component breakdown, explanation, and product-relevance summary. Qualification is `qualified`, `unqualified`, or `rejected`.

### Evidence

`url`, `registrable_domain`, `source_type`, `published_at`, `retrieved_at`, `last_verified_at`, `expires_at`, `freshness_policy`, `content_hash`, `excerpt`, `http_status`, `provider`, `run_id`, `byte_length`.

`published_at` is the date the source gives for the content, when one is present. `retrieved_at` is when BuyerScout fetched it. `last_verified_at` is when the stored excerpt was last checked against the source. `expires_at` is optional. A null `expires_at` does not expire the evidence. `freshness_policy` records the policy id used for that row.

`source_type`: `search_snippet`, `page_extract`, `procurement_notice`.

### Claim

`company_id`, `run_id`, `claim_type`, `value`, `status`, `evidence_ids`, `provenance`.

`claim_type`: `legal_name`, `website`, `us_presence`, `business_description`, `geographic_coverage`, `product_or_service`, `public_contact`, `product_relevance`.

`status`: `verified`, `inferred`, `unverified`, `contradicted`.

A `verified` claim cites one or more `page_extract` or `procurement_notice` evidence rows whose excerpt contains the supporting text. A `search_snippet` cannot verify a claim.

### Public contact

Stored only as `contact_page_url`, `generic_phone`, or `generic_inbox`, and only when the value appears in a fetched company source. Named personal contacts are dropped before persistence.

### Role assignment

`role`, `status` of `verified` or `inferred`, `evidence_ids`, and provenance. Role ids must exist in the pack used for the run.

### Buying signal

`signal_type`, `directness`, `strength`, `source_date`, `evidence_id`, `summary`.

`signal_type`: `procurement_opportunity`, `request_for_proposal`, `new_facility`, `infrastructure_expansion`, `product_portfolio_expansion`, `technology_upgrade`.

`directness`: `direct`, `indirect`, `inferred`.

`strength`: `low`, `medium`, `high`.

A `direct` signal cites a procurement notice or a page that states a purchase, bid, or solicitation for a relevant capability, and it has a source date. An `indirect` signal cites a dated page about a facility, expansion, or technology change without a purchase action. An `inferred` signal is a model conclusion and remains labeled as such.

### Provenance

`extractor_kind` of `rule` or `llm`, `name`, `version`, optional `model`, optional `prompt_version`, and `schema_version`.

### Checkpoint

`run_id`, `node_name`, `sequence`, and a JSON state of ids and counts. The research workflow writes one row after planning, after each search, and after the terminal save. Writing is idempotent on `(run_id, sequence)`. Page bodies, credentials, and raw provider payloads are not copied into the checkpoint. These rows do not resume a run. A restart marks an unfinished run failed. A run created before this writer has no checkpoint rows. That absence is historical, not a missing company.

## 8. Evidence and provenance

1. A company row is created only from a retrieved URL.
2. Every material claim stores evidence ids. A claim with no evidence is `unverified` and scores as zero.
3. Verified and inferred statements use different claim statuses and cannot be displayed as the same kind of fact.
4. The excerpt stored for a citation is a substring of the fetched document. The integrity check is exact containment after the same whitespace normalization used at write time.
5. The default freshness policy, `reverify_after_14_days`, schedules another look at the source 14 days after `last_verified_at`. That interval is not an expiration. Evidence with a null `expires_at` stays visible with its timestamps. A failed refetch does not delete the row and does not by itself change a verified claim into an inference.
6. The pack hash and prompt version used for a run are stored so a fixture evaluation can be repeated.

## 9. Entity resolution

1. Create each new company with a new internal id. Matching never uses that id as a guess about the real world.
2. Compute the registrable domain with the vendored public-suffix snapshot in `backend/app/workflow/public_suffix_list.dat`. The file header records the publicsuffix.org version and commit. Tests and the API do not download a replacement list. ICANN and private sections are both applied, so a private suffix such as `blogspot.com` does not merge unrelated hosts. Reserved `.example` names are not ICANN suffixes in that snapshot; the default rule keeps each registrable `.example` name distinct. An IP address has no registrable domain. Compare `canonical_domain` and `alternative_domains` in lowercase.
3. If a candidate domain matches one of those fields, attach the new evidence to that company and store any newly seen name on `alternative_names`.
4. If the candidate has no domain, merge only when the normalized name exactly equals `canonical_name` or an `alternative_name` on a company that also has no domain. Normalization lowercases, strips punctuation, and removes the suffixes `inc`, `llc`, `corp`, `ltd`, and `co`.
5. Otherwise keep a separate company id.
6. Leave `parent_company_id` empty unless a later phase has evidence for the relationship.
7. Semantic similarity is out of scope. See [adr/002-identity-and-scoring.md](adr/002-identity-and-scoring.md).

## 10. Scoring

The ranking engine is industry-agnostic. It loads weights, component point tables, signal caps, and the qualification threshold from the versioned industry pack used for the run. It does not embed industry numbers in code. The tables in this section are the initial weights carried by `home_appliances`. Phase 2 stores them and does not rank companies.

Component maximums for that pack:

| Component | Maximum | Applicability |
| --- | --- | --- |
| `product_relevance` | 25 | Always |
| `buyer_role_compatibility` | 20 | Always |
| `geographic_relevance` | 15 | Always |
| `commercial_fit` | 15 | Only when the request includes structured characteristics |
| `buying_signal_strength` | 15 | Always |
| `evidence_quality` | 10 | Always |

Normalized score = `earned / applicable_maximum * 100`, rounded to one decimal for display. Persisted scoring uses the unrounded ratio and the component integers.

### Product relevance

The product profile stores attribute ids. A verified `product_relevance` claim may link a company to one of those ids. `overlap_count` is the number of distinct attribute ids with at least one verified link. The score is an integer:

| `overlap_count` | Points |
| --- | --- |
| 0 | 0 |
| 1 | 10 |
| 2 | 18 |
| 3 or more | 25 |

The LLM may propose a link. The link counts only when the claim is `verified`.

### Buyer-role compatibility

| Condition | Points |
| --- | --- |
| At least one buyer-compatible role is verified, and `competitor` is not verified | 20 |
| A buyer-compatible role and `competitor` are both verified | 10 |
| A buyer-compatible role is only inferred | 8 |
| Role is `unknown`, or the only verified role is `competitor` | 0 |

### Geographic relevance

| Condition | Points |
| --- | --- |
| U.S. presence is verified and matches every requested region, or no region was requested | 15 |
| U.S. presence is verified and a requested region is not evidenced | 10 |
| U.S. presence is `not_found`, `contradicted`, or missing | 0 |

Missing U.S. presence scores zero and is not stored as a confirmed negative. `not_found` and `contradicted` also score zero. Verified U.S. market presence is a qualification gate, recorded in [adr/004-us-market-presence-qualification.md](adr/004-us-market-presence-qualification.md). Any presence other than `verified` keeps the company off the qualified shortlist. A headquarters outside the United States does not fail the gate when presence is verified, and it is not a stored scoring field. The pack weights and threshold are unchanged.

### Commercial fit

Each requested characteristic is matched only by a verified claim. The integer score is 15 times the matched count, divided by the requested count, with halves rounded away from zero. Unknown and unmatched characteristics stay unmatched. Operator free text does not score. If no structured characteristics were requested, omit this component from the denominator.

### Buying-signal strength

Use the strongest eligible group. Additional signals are listed in the explanation and do not raise the cap.

| Strongest evidence | Cap |
| --- | --- |
| At least one direct signal | 15 |
| Indirect signals only | 8 |
| Inferred signals only | 3 |
| No signals | 0 |

### Evidence quality

Start at 0 and add points, with a cap of 10:

- +4 when a page extract from the company registrable domain has a content hash and its content is substantive. A boilerplate or insufficient page scores 0 for this term. HTTP 200 and a content hash are not commercial evidence. Stored historical scores are not recomputed.
- +3 when at least two material claims are verified.
- +2 when verified evidence comes from at least two registrable domains.
- +1 when every cited evidence row has `retrieved_at`.

### Qualification gates

A run-company is `qualified` only when all of the following are true:

- The unrounded normalized score is at least the pack's `qualification_threshold`. For the initial home appliances pack that threshold is 60. Display rounding cannot change qualification.
- Product relevance points are greater than 0.
- At least one buyer-compatible role is verified.
- At least one verified claim cites `page_extract` or `procurement_notice` evidence.
- The company is not competitor-only.
- U.S. market presence is `verified`. Any other state, including missing, fails the gate `verified U.S. market presence is required`.

A competitor-only company is `rejected`, and its failed-gate list is exactly `competitor-only`. Every other failed gate is `unqualified`. The explanation lists the failed gates. The company, its score, and its evidence remain stored.

## 11. Industry configuration

Packs are YAML files under `config/industries/`. The loader validates them with the generic schema. `home_appliances` is the only pack in the MVP. The API refuses a request for an unknown pack.

Required pack fields:

```yaml
id: home_appliances
display_name: Home Appliances and Commercial Kitchen Equipment
version: 1
roles:
  - id: importer
    label: Importer
    buyer_compatible: true
    description: Buys goods abroad and brings them into the United States.
product_categories:
  - id: residential_dishwashers
    label: Residential dishwashers
    terms:
      - residential dishwashers
characteristics:
  - id: imports_goods
    label: Imports goods into the United States
exclusions:
  - id: job_board
    description: Employment or recruiting pages
search:
  query_templates:
    - "{product} {role} {geography}"
  negative_keywords:
    - careers
signals:
  allowed_types:
    - procurement_opportunity
    - request_for_proposal
    - new_facility
    - infrastructure_expansion
    - product_portfolio_expansion
    - technology_upgrade
scoring:
  weights:
    product_relevance: 25
    buyer_role_compatibility: 20
    geographic_relevance: 15
    commercial_fit: 15
    buying_signal_strength: 15
    evidence_quality: 10
  qualification_threshold: 60
freshness_policy:
  id: reverify_after_14_days
  reverify_after_days: 14
  expires: false
```

The shipped pack is `config/industries/home_appliances.yaml`. It includes every role in the PRD. The block above is a schema illustration. Optional `reference_domains` may be present and empty. A reference domain is a hint and cannot assign `competitor` or any other role without evidence.

Requests may use characteristic ids from the pack only. Unknown buyer categories and unknown characteristic ids are validation errors.

## 12. Provider interfaces

Ports return typed objects or a typed provider error. They do not return raw SDK dictionaries to the workflow.

| Port | Operation | MVP adapter |
| --- | --- | --- |
| `SearchProvider` | `search(query, limit, timeout)` | Tavily when live; fixture fake in tests |
| `PageFetchProvider` | `fetch(url, timeout, max_bytes)` | Direct HTTP by default; Firecrawl when rendering is enabled |
| `ProcurementProvider` | `search_opportunities(query, posted_from, posted_to, limit)` | SAM.gov for federal notices |
| `LlmProvider` | `complete_structured(task, schema, messages, timeout)` | Anthropic when live; fixture fake in tests |

The Phase 3 ports take a validated request object: `SearchRequest`, `FetchRequest`, and `ProcurementRequest`. Responses keep the provider name, `provider_mode` (`fake`, `demo`, or `live`), the source URL the provider returned, and the retrieval time. Adapters do not invent URLs or source metadata. A research run stores the mode that created it. Later reads use that stored value.

`PageFetchProvider` receives a URL only after the SSRF and denylist policy accepts it. The accepted hop is copied into a frozen `ConnectionTarget` on `FetchRequest.connection`: original URL, scheme, hostname, port, and pinned IP addresses. Adapters do not follow redirects. The live direct fetcher connects to one pinned address, keeps the original hostname for the Host header and TLS server name, and the registry obtains a new target for every redirect. [adr/005-pinned-live-fetch.md](adr/005-pinned-live-fetch.md) records the httpcore pin. Firecrawl does not inherit that pin.

The composition root constructs live adapters only when live mode is enabled and `require_live_credentials` succeeds. Missing required credentials, an unknown model id, or live mode combined with demo mode raises `live_providers_disabled` before an adapter factory runs. It does not fall back to a fake. The default composition root injects fakes when live mode is off. Demo mode labels catalog responses `demo`.

Capability details that still need vendor confirmation are listed in [DATA_SOURCES.md](DATA_SOURCES.md). Ports stay stable if a vendor path changes; the adapter owns the vendor schema.

## 13. API contracts

Base URL is local. The Phase 1 process binds to `127.0.0.1:8000` by default. There is no authentication in the MVP. The API is not a public internet service.

### Phase 1

`GET /health` returns 200:

```json
{"status": "ok", "service": "buyerscout-api", "version": "0.1.0"}
```

`GET /ready` returns 200 `{"status":"ok","database":"ok"}` when PostgreSQL answers. It returns 503 `{"status":"unavailable","database":"not_configured"}` when `BUYERSCOUT_DATABASE_URL` is unset, and 503 `{"status":"unavailable","database":"unreachable"}` when the URL is set and the probe fails.

Health never opens a database connection and never calls a provider.

### Phase 2

`POST /api/v1/product-intelligence` accepts a product description and targeting preferences. It returns a product profile, an ideal customer profile, and a search plan. The response field `analysis_source` is `fake_provider` for this phase. That output is not a live model analysis.

```json
{
  "industry_id": "home_appliances",
  "product_description": "Residential dishwashers for export to importers in California.",
  "geography": {"country": "US", "regions": ["CA"]},
  "buyer_categories": ["importer"]
}
```

`geography.country` must be `US`. `product_description` is 20 to 5,000 characters. Empty `buyer_categories` means all buyer-compatible roles in the pack. Unknown industries return HTTP 404 and `industry_not_found`. Invalid input returns HTTP 400 and `validation_error`. The error document is the object defined below. This route does not create a research run and does not search the web.

### Phase 6 API

Phase 6 serves these routes. Unknown industries use HTTP 404 and the error code `industry_not_found`.

| Method and path | Result |
| --- | --- |
| `GET /api/v1/industries` | Packs loaded at startup |
| `GET /api/v1/industries/{industry_id}` | One pack summary, or 404 `industry_not_found` |
| `POST /api/v1/research-runs` | 202 `{id, status: queued}` |
| `GET /api/v1/research-runs` | Recent runs |
| `GET /api/v1/research-runs/{run_id}` | Status, stop reason, usage, counts |
| `POST /api/v1/research-runs/{run_id}/cancel` | 202, or 409 when terminal |
| `GET /api/v1/research-runs/{run_id}/companies` | Ranked companies and qualification |
| `GET /api/v1/research-runs/{run_id}/companies/{company_id}` | Claims, roles, signals, evidence |
| `GET /api/v1/research-runs/{run_id}/export.csv` | CSV when status is `completed` or `completed_partial`; otherwise 409 |

Create request:

```json
{
  "industry_id": "home_appliances",
  "product_description": "Residential dishwashers for export to importers in California.",
  "target_geography": {"country": "US", "regions": ["CA"]},
  "buyer_categories": ["importer"],
  "company_characteristics": {
    "attributes": [{"name": "imports_goods", "value": "true"}]
  }
}
```

`country` must be `US`. `product_description` is 20 to 5,000 characters. Empty `buyer_categories` means all buyer-compatible roles in the pack. Empty characteristics omit commercial fit from scoring.

An optional `Idempotency-Key` header returns the original run for a repeated create with the same body. A reused key with a different body returns 409.

Error body:

```json
{
  "error": {
    "code": "validation_error",
    "message": "country must be US",
    "run_id": null,
    "retryable": false
  }
}
```

Error codes: `validation_error`, `industry_not_found`, `live_providers_disabled`, `budget_exhausted`, `provider_timeout`, `provider_rate_limited`, `provider_auth`, `provider_upstream`, `fetch_blocked`, `llm_schema_invalid`, `run_not_found`, `conflict`.

CSV columns: `company_name`, `primary_domain`, `qualification`, `score`, `roles`, `us_presence`, `geography`, `product_relevance`, `buyer_role_score`, `geographic_score`, `commercial_fit_score`, `signal_score`, `evidence_score`, `top_signal`, `evidence_urls`, `run_id`, `provider_mode`. Leave `commercial_fit_score` empty when that component does not apply. `provider_mode` is `fake` while live providers are disabled. Text cells that begin with `=`, `+`, `-`, `@`, a tab, or a carriage return are prefixed with a single quote so a spreadsheet does not treat them as formulas. Numeric score cells are not prefixed.

## 14. Error handling

| Condition | Behavior |
| --- | --- |
| Request fails schema or pack constraints | 400 or 404. No run is started. |
| Live mode is off and the run requires live providers | Fail the run with `live_providers_disabled` before any outbound call. Fixture mode is selected explicitly by tests and by the offline demo. |
| Timeout, HTTP 429, 502, 503, or 504 | Retry with jitter up to `max_attempts`. |
| HTTP 400, 401, 403, or 404 | Do not retry. Record the provider error. |
| HTTP 429 `Retry-After` | Wait up to 30 seconds and only inside the remaining run budget. |
| SSRF or denylist rejection | Record `fetch_blocked` and continue with other URLs. |
| Website HTTP 401 or 403 | Record `website_access_denied` on the fetch attempt. This is not a Tavily or Anthropic authentication failure. |
| `robots.txt` denial | Record `robots_denied` and do not fetch the page. Do not use Firecrawl to bypass it. |
| LLM schema invalid twice | Discard the item, or fail the run for product and ICP steps. |
| Budget hit | Stop with the status table in section 5. Keep companies already written. |
| Process crash | On the next startup this process marks leftover `queued` and `running` runs `failed` with `process_interrupted`. It does not resume them. Automatic resume is not an MVP feature. |

Partial provider data is retained. The client can tell a partial run from a completed run by `status` and `stop_reason`.

## 15. Run budgets

Planning defaults for one run:

| Limit | Default |
| --- | --- |
| `max_iterations` | 3 |
| `target_qualified` | 10 |
| `max_discovered_companies` | 25 |
| `max_search_queries` | 12 |
| `max_results_per_query` | 5 |
| `max_pages_per_company` | 4 |
| `max_page_bytes` | 1000000 |
| `max_llm_calls` | 40 |
| `max_runtime_seconds` | 600 |
| `fetch_concurrency` | 4 |
| `llm_concurrency` | 2 |
| `http_connect_timeout_seconds` | 5 |
| `http_read_timeout_seconds` | 20 |
| `max_redirects` | 3 |
| `max_attempts` | 3 |
| `llm_timeout_seconds` | 60 |

The 14-day figure is the default `reverify_after_days` in the pack freshness policy. It is not a global expiration time.

Settings may lower these defaults. They must not raise them above a server-side ceiling equal to the defaults during the MVP.

Phase 3 counts provider attempts against that table. A search call uses `max_search_queries`. An LLM call uses `max_llm_calls`. A page fetch uses `max_pages_per_company * max_discovered_companies`. A procurement call uses `max_search_queries`, because the table has no separate procurement cap and this phase does not add one. There is no dollar price. Each attempt, including a retry, consumes one unit and is not refunded. A started attempt is settled once when the provider raises, when an unexpected exception escapes, or when the task is cancelled. Cancellation does not continue the retry loop and does not refund the attempt. A reservation released before the call starts is not an attempt. When another useful search iteration remains and more than one fetch unit is left, the workflow leaves one unit unused and does not start a retry of a lower-priority page. That choice does not raise the ceiling. A URL-policy rejection made before the adapter is called does not consume the fetch budget.

The ledger belongs to one `ProviderRun` from `open_run`. Concurrent calls on that run share its lock and cannot pass the ceiling together. Another run has another ledger. The registry does not keep a process-wide ledger. A run may lower a limit. It cannot raise one above the limits approved for that registry. A search or procurement request whose `run_id` differs from the owning run is rejected before a provider call. A request with no `run_id` is assigned the owning run's id.

`max_runtime_seconds` is that run's monotonic deadline. The composition root passes it into retry admission and retry waits. It is not the per-request timeout. `timeout_seconds` on a request, bounded by the 5-second connect and 20-second read ceilings, is what stops an in-flight call. The research workflow checks the remaining time before it starts a search, a page fetch, or a procurement call. The deadline does not cancel a provider call that has already started. Cancelling a running task is cooperative: it stops at the next await and does not refund an attempt that already started.

## 16. Logging

Logs are single-line JSON to stdout. Each line includes `timestamp`, `level`, `logger`, `message`, and `service`. A line includes `run_id` when a run exists. Logs may include provider name, URL host, status code, byte length, and content hash. Provider lines also include `attempt`, the try index of that call, and `budget_consumed`, the run ledger's cumulative attempted count for the operation. They must not include API keys, authorization headers, database passwords, raw page bodies, or full prompt payloads.

## 17. Settings

Phase 1 reads:

| Variable | Default |
| --- | --- |
| `BUYERSCOUT_ENVIRONMENT` | `local` |
| `BUYERSCOUT_LOG_LEVEL` | `INFO` |
| `BUYERSCOUT_DATABASE_URL` | unset |
| `BUYERSCOUT_BIND_HOST` | `127.0.0.1` |
| `BUYERSCOUT_BIND_PORT` | `8000` |
| `BUYERSCOUT_LIVE_MODE` | `false` |
| `BUYERSCOUT_DEMO_MODE` | `false` |
| `BUYERSCOUT_WEB_ORIGIN` | `http://127.0.0.1:3000` |
| `BUYERSCOUT_TAVILY_API_KEY` | unset |
| `BUYERSCOUT_ANTHROPIC_API_KEY` | unset |
| `BUYERSCOUT_ANTHROPIC_MODEL` | unset |
| `BUYERSCOUT_FIRECRAWL_ENABLED` | `false` |
| `BUYERSCOUT_FIRECRAWL_API_KEY` | unset |
| `BUYERSCOUT_SAM_GOV_ENABLED` | `false` |
| `BUYERSCOUT_SAM_GOV_API_KEY` | unset |

Live mode remains false unless the operator sets it. Required live credentials are the Tavily key, the Anthropic key, and a model id from the documented allowlist. Firecrawl and SAM.gov are read only when their enable flags are true. Dollar cost stays unknown. Token counts and reported credits are stored only when the provider returns them.

## 18. Testing strategy

| Layer | What it proves | Network |
| --- | --- | --- |
| Unit | Scoring, dedup, pack validation, URL policy, budget math | None |
| API | HTTP status and error bodies through the ASGI app | None |
| Workflow | Fixture discovery through ranking | None |
| Adapter contract | Fakes and live adapters share the port types | None in CI |
| Evaluation | Metrics in [EVALUATION.md](EVALUATION.md) | None for the fixture suite |
| Optional manual | One live run enabled by the operator | Live, outside CI |

CI runs pytest, Ruff, and mypy against PostgreSQL, then a dashboard job that lints, typechecks, builds, and runs Playwright. It does not receive provider credentials. Database tests stay on loopback `buyerscout_test` and do not call paid APIs. Phase 1 ready-check tests still cover the unset-database path.

The Phase 5 offline end-to-end fixture test must finish in under 5 seconds. That bound is a regression guard for the offline path, not a live-service SLA.

## 19. Frontend

Phase 7 adds a Next.js, TypeScript, Tailwind, and shadcn/ui app in `frontend/`. Routes:

- `/` creates a run and lists recent runs.
- `/runs/[id]` shows status, the qualified shortlist, and the other researched companies with the reasons they are held.
- `/runs/[id]/companies/[companyId]` shows the score breakdown, verified and inferred claims, evidence links and excerpts, buying signals, and U.S. presence.

The export control calls the CSV endpoint. The UI has no chat surface and no free-form agent transcript. The browser calls only `NEXT_PUBLIC_BUYERSCOUT_API_ORIGIN`, which defaults to `http://127.0.0.1:8000` and is fixed at build time. The API allows `BUYERSCOUT_WEB_ORIGIN` and the localhost alias of that same port. The allowlist is not `*`.

With live mode off, ordinary fake search returns no results. `BUYERSCOUT_DEMO_MODE=true` selects the checked-in offline catalog on reserved `*.example` hosts. That catalog is fixture provider output. It is not a user-supplied company list and it is not live discovery. The screen and the API notice say so. The company list follows the API `limit` and `offset`, and the run progress counts stay the counts for the whole run.

## 20. Traceability

| Phases | Primary requirements |
| --- | --- |
| 1 | NFR-1, NFR-4, NFR-6, NFR-10 |
| 2 | FR-18, FR-19, and the models behind FR-6 |
| 3 | NFR-2, NFR-3, NFR-7, NFR-8 |
| 4 | FR-1, FR-2, FR-3, and FR-20 |
| 5 | FR-4 through FR-15 on fixtures |
| 6 | FR-17 and the research-run API |
| 7 | FR-16 |
| 8 | FR-4 with live providers; CI still follows NFR-8 |
| 9 | NFR-9 and [EVALUATION.md](EVALUATION.md) |
