# BuyerScout AI — project summary

BuyerScout AI turns a product description into an evidence-backed shortlist of potential U.S. commercial buyers, using public sources, a bounded research workflow, and deterministic qualification.

This note is for a portfolio or interview. It does not add product scope. Fixture metrics are not production accuracy, and the project has no demonstrated commercial outcome.

## Architecture

A Next.js dashboard calls one FastAPI process. `ResearchJobs` tracks in-process `asyncio` tasks for that process. The research itself is one LangGraph graph with 14 nodes in `backend/app/workflow/research.py`. Provider calls go through a registry with fake, demo, and live modes. PostgreSQL stores runs, companies, evidence, claims, roles, signals, and scores. The evaluation harness reuses the workflow with fake providers and an in-memory store.

The LLM is limited to language understanding and schema-constrained extraction. Deduplication, budgets, evidence checks, and scoring are ordinary code. The industry pack holds home-appliances terms, weights, and the qualification threshold.

## Engineering decisions

- One modular monolith instead of a queue, a vector database, or a set of services. Those options are not implemented.
- A company is created only from a URL a provider returned. The primary key is an internal id, not a domain.
- Verified U.S. market presence is required to qualify. A foreign headquarters stays eligible when that presence is verified.
- Missing evidence adds no points. Competitor-only companies are rejected.
- Live mode defaults off. It cannot be combined with demo mode. A missing credential fails closed.
- Direct fetch rejects non-public addresses and dials a pinned address. The Host header and TLS name stay on the original hostname.

## Challenges and tradeoffs

Public search results mix buyer sites with publishers and directories. The workflow classifies sources and refuses to turn a publisher into a company, at the cost of missing a buyer that never appears in the provider results.

Page text is untrusted. Extraction is checked against the retrieved document, which rejects some fluent but unsupported claims and still depends on the pages the fetcher was able to store.

Registrable-domain deduplication is explainable and stable. It leaves two domains for one organization as two rows. The fixture measures that residual instead of hiding it with a semantic matcher.

The in-process task manager keeps the runtime small. A restart cannot resume a running graph. Completed rows stay in PostgreSQL.

## Testing and evaluation

The offline suite does not call Tavily, Firecrawl, SAM.gov, Anthropic, or an external website. The Phase 9 local gate was Ruff clean, mypy success on 62 source files, and 307 pytest passes against loopback `buyerscout_test`. CI also runs the fixture evaluation and the dashboard lint, typecheck, build, and Playwright job.

Dataset `home_appliances_v1` has 11 hand-authored cases. Labels are applied after `run_research` returns. They are not search seeds.

| Metric | Result |
| --- | --- |
| Pooled Precision@5 | 5/5 |
| Pooled Precision@10 | 10/10 |
| Pooled buyer precision | 13/14 |
| Macro buyer precision | 0.75 across 4 cases |
| Discovery recall | 16/17 |
| Qualified-buyer recall | 13/17 |
| Role exact-set accuracy | 16/21 |
| Evidence integrity | 33/33 |
| Claim support | 31/33 |
| Direct buying-signal precision | 1/2 |

Dollar cost is null because no price table is checked in. The 0 ms latency is the fixture clock. Three bounded live runs finished partial with no qualified buyers and no verified commercial claim.

## Known limitations

Real-world buyer-discovery effectiveness is unmeasured. Firecrawl and SAM.gov are not live-verified. There is no authentication. The local Compose database password is a development default, not a production secret. Semantic deduplication, a worker queue, and a hosted deployment are out of scope.

## Future improvements

These are options, not a committed phase:

- A checked-in price table with an effective date, so cost can be estimated from measured usage.
- An approved live evaluation that still refuses to seed candidates from the gold file.
- Live verification of the optional Firecrawl and SAM.gov adapters.
- A human review loop for the residual duplicate cluster before any semantic matcher.
- Authentication and a non-local deployment only after a new architecture decision.

## Resume bullets

Use one version. Do not combine them into a claim of revenue, adoption, or successful live discovery.

### Software engineering / backend engineering

- Built a Python 3.12 FastAPI service that runs one 14-node LangGraph workflow and persists evidence, claims, roles, and scores in PostgreSQL.
- Enforced per-run search, fetch, and LLM budgets, and pinned live HTTP fetches to a validated public address so DNS rebinding cannot move the connection.
- Kept qualification deterministic: missing evidence scores zero, unverified U.S. presence cannot qualify, and a stopped run still persists partial companies.

### AI engineering / data science

- Restricted the LLM to schema-constrained extraction and kept deduplication, evidence checks, and scoring in deterministic code.
- Required a provider URL and a stored excerpt before a material claim, and stored inferences separately from verified facts.
- Wrote an offline harness for 11 hand-authored cases whose labels never enter discovery, and published precision and recall with explicit denominators and null reasons.

### Solutions engineering / technical sales

- Turns one product description into a ranked U.S. buyer shortlist with role labels, source excerpts, and CSV export for an export-sales user.
- Shows why a company is held back, including missing or contradicted U.S. presence and a competitor-only rejection, using a synthetic offline catalog when no API keys are configured.
- Separates the offline fixture benchmark from live research: three bounded live runs produced no qualified buyer, and fixture precision is not a production claim.

## Interview talking points

**Why LangGraph.** The research loop is a fixed graph: interpret, plan, search, fetch, extract, verify, score, then either search again or persist. LangGraph expresses those 14 nodes and the two conditional edges. The product did not need a free-form multi-agent swarm.

**Why PostgreSQL.** A run has many relational rows: queries, companies, evidence, claims, roles, and signals. Transactions keep a partial run consistent. The workload is not a vector search, so pgvector was not added.

**Why scoring is separate from extraction.** The model proposes structured facts. Code decides whether the excerpt supports them, applies the industry-pack weights, and enforces the U.S. presence gate. A fluent extraction cannot award points by itself.

**How SSRF and DNS pinning work.** The URL policy resolves the host and rejects loopback, private, shared, and link-local addresses, including cloud metadata. The accepted addresses are frozen on the request. The direct fetcher dials that pin and ignores a later hostname lookup. The Host header and TLS server name stay on the original host. Redirects are checked again. Offline tests inject the resolver and do not query public DNS.

**How budgets are enforced.** Each run has ceilings for iterations, searches, pages, LLM calls, and runtime. The provider run counts attempts, including failures. The graph stops into `persist_results` when the budget or the target says to stop.

**How partial failures are handled.** A provider error or an exhausted budget can finish as `completed_partial` when any company was saved, or `failed` when none was. Discovered companies that were not scored are stored unprocessed with null scores. They do not become qualified.

**How evaluation labels are isolated.** The fixture runner passes `research_input` and scripted provider responses into `run_research`. Gold labels are pooled only after the run returns. The held-out domain `unretrieved-buyer.example` is absent from the discovery inputs. Live recall stays null with reason `open_world` because the web is not a closed label set.

**Why offline and live results differ.** The fixture has known pages and known relevant buyers, so precision and recall have denominators. The live web does not. The three live runs also stopped partial under a smoke budget, with no qualified company. Comparing those outcomes as if they were the same measurement would overstate the product.
