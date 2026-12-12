# BuyerScout AI

BuyerScout AI researches potential U.S. commercial buyers for an overseas manufacturer. The user supplies a product description and buyer categories. The system does not accept a seed company list. It plans public searches, keeps only companies backed by a retrieved URL, checks the evidence, and returns a ranked research report.

Engineering validation through Phase 9 is complete. Real-world buyer-discovery effectiveness is not established. The checked-in benchmark uses a hand-authored fixture corpus and fake providers. Three bounded live research runs finished partial, with no qualified buyers and no verified commercial claim.

## Project overview

An export-sales or market-research user needs a sourced shortlist of U.S. importers, distributors, wholesalers, and related buyers. Public web results mix company sites with publishers, directories, and competitors. BuyerScout separates those cases, requires verified U.S. market presence before qualification, and keeps a foreign headquarters eligible when that presence is verified.

The first industry pack is home appliances. Industry terms live in the pack. The research workflow stays industry-agnostic.

Detailed product scope is in [docs/PRD.md](docs/PRD.md). The phase record is in [docs/ROADMAP.md](docs/ROADMAP.md).

## Product demonstration

The offline demo needs no provider credentials. Set `BUYERSCOUT_DEMO_MODE=true` and leave `BUYERSCOUT_LIVE_MODE` false. The dashboard loads a checked-in catalog of synthetic companies on `.example` domains. Those companies are not real discovered buyers.

The walkthrough is [docs/portfolio/DEMO.md](docs/portfolio/DEMO.md). Phase 7 captures of the offline catalog are in [docs/images/phase-07/](docs/images/phase-07/).

## Key features

- Product profile, ideal customer profile, and a search plan from one product description.
- Company records created only from URLs a provider returned.
- Commercial roles, with buyers separated from competitors and unrelated publishers.
- Evidence excerpts and source URLs on material claims. Inferences are stored separately from verified facts.
- Deterministic scoring. Missing evidence scores zero. Verified U.S. presence is a qualification gate.
- Partial results are persisted when a budget or provider failure stops the run.
- CSV export of the persisted run.
- An offline evaluation harness with versioned labels that are not passed into discovery.

## System architecture

One FastAPI process owns the HTTP API, an in-process task manager, the research workflow, provider adapters, and PostgreSQL persistence. The Next.js dashboard is a local client. The evaluation harness calls the same workflow with fake providers and an in-memory store.

```mermaid
flowchart LR
  dashboard["Next.js dashboard"]
  api["FastAPI application"]
  jobs["ResearchJobs task manager"]
  workflow["LangGraph research workflow"]
  registry["Provider registry"]
  search["Search: fake, demo catalog, or Tavily"]
  fetch["Page fetch: fake, direct HTTP, optional Firecrawl"]
  llm["LLM: fake or Anthropic"]
  procurement["Procurement: fake, or optional SAM.gov"]
  db[("PostgreSQL")]
  harness["Evaluation harness"]

  dashboard --> api
  api --> jobs
  api --> db
  jobs --> workflow
  workflow --> registry
  workflow --> db
  registry --> search
  registry --> fetch
  registry --> llm
  registry --> procurement
  harness --> workflow
```

`ResearchJobs` is an in-process `asyncio` task set. It is not a separate worker, and a restart does not resume a task. Redis, Celery, pgvector, and a cloud deployment are not implemented.

The design record is [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/adr/001-architecture.md](docs/adr/001-architecture.md).

## Agentic research workflow

The compiled graph has these 14 nodes, in `backend/app/workflow/research.py`:

```mermaid
flowchart TD
  startNode([Start]) --> interpret_product
  interpret_product --> build_icp
  build_icp --> plan_queries
  plan_queries -->|"stop already set"| persist_results
  plan_queries -->|"continue"| search
  search --> extract_candidates
  extract_candidates --> resolve_entities
  resolve_entities --> fetch_sources["fetch_sources: content-quality check"]
  fetch_sources --> extract_company
  extract_company --> verify_evidence
  verify_evidence --> classify_roles
  classify_roles --> extract_signals
  extract_signals --> score_companies
  score_companies --> decide_iteration
  decide_iteration -->|"budget, target, or no new query"| persist_results
  decide_iteration -->|"another iteration"| search
  persist_results --> endNode([End])
```

`fetch_sources` calls `assess_content` on each retrieved page. Thin or boilerplate pages do not support qualification. `decide_iteration` is deterministic. It can run another search until the target, the iteration cap, or a provider budget stops the run. `persist_results` writes scored companies and, when a company was discovered but not scored, an unprocessed row with null scores.

Ordinary ceilings are 3 iterations, 10 target qualified companies, 12 searches, 40 LLM calls, and 600 seconds. The limits live in `backend/app/providers/budget.py`.

## Technology stack

| Area | Choice |
| --- | --- |
| API | Python 3.12, uv, FastAPI, Uvicorn, Pydantic |
| Workflow | LangGraph |
| Database | PostgreSQL 16, SQLAlchemy, Alembic |
| Dashboard | Next.js 16, React 19, TypeScript |
| Search | Fake provider, demo catalog, or Tavily when live mode is on |
| Pages | Fake fetch, direct HTTP, optional Firecrawl |
| LLM | Fake extractor, or Anthropic when live mode is on |
| Procurement | Fake provider, or optional SAM.gov |
| Checks | pytest, Ruff, mypy, Playwright |

## Evaluation and benchmark results

The source of truth is the offline fixture report for dataset `home_appliances_v1`, version 1, industry pack `home_appliances`, hash `abdd1721639011e95f07e00c34f80030b9eae53e26a247a3a75a7ecf7a83096a`.

The report covers 11 independent research cases. Labels were hand-authored. Discovery received the research input and fake provider responses, not the gold buyer list. `live` is false and `provider_mode` is fake. This is not production accuracy.

Headline Precision@K pools qualified companies from all 11 cases into one ranking. It is not single-request Precision@K. Macro precision is the unweighted mean of the per-case values that have a denominator. Per-case Precision@5 and Precision@10 stay null with `insufficient_k` when that case has fewer than 5 or 10 qualified companies. Only `qualifying_buyers` has enough qualified companies for those two rows, so their macro sample size is 1 case.

| Metric | Aggregation | Result |
| --- | --- | --- |
| Precision@5 | pooled | 5/5 |
| Precision@10 | pooled | 10/10 |
| Buyer precision | pooled, all qualified companies | 13/14 |
| Buyer precision | macro | 0.75 across 4 cases |
| Discovery recall | pooled | 16/17 |
| Qualified-buyer recall | pooled | 13/17 |
| Buyer-role exact-set accuracy | pooled | 16/21 |
| Evidence integrity | pooled | 33/33 |
| Semantic claim support | pooled | 31/33 |
| Direct buying-signal precision | pooled | 1/2 |

`quartz-template.example` is the qualified company that is not a relevant buyer, and both of its predicted claims are unsupported. Discovery recall misses `unretrieved-buyer.example`. Qualified-buyer recall also excludes one returned company that did not qualify and two unscored companies. `duplicate_rate` is 1 extra predicted company over 1 gold cluster. That is not a global duplication rate. `false_merge_count` is 0.

The stored fixture-clock latency is 0 ms because the offline store stamps the start and finish with the same fixture time. That is not measured execution time. `fixture_execution_ms` in the report is a local monotonic diagnostic and varies by machine. Provider usage on this fixture is 30 fake searches, 20 fake fetches, 82 fake LLM calls, and 0 procurement calls. Dollar cost is null with reason `price_table_absent`. Monetary cost is unknown.

Reports:

- [docs/evaluation/home_appliances_v1/report.json](docs/evaluation/home_appliances_v1/report.json)
- [docs/evaluation/home_appliances_v1/report.md](docs/evaluation/home_appliances_v1/report.md)
- [backend/evaluation/datasets/PROVENANCE.md](backend/evaluation/datasets/PROVENANCE.md)
- Metric definitions: [docs/EVALUATION.md](docs/EVALUATION.md)

Reproduction, from `backend/`. This command rewrites the report files:

```bash
uv run python -m app.evaluation --dataset home_appliances_v1 --output ../docs/evaluation/home_appliances_v1
```

A read-only check can use `--output /tmp/buyerscout-eval`. The stable rows match aside from the timestamp, the output path in the command string, and `fixture_execution_ms`.

## Engineering and security decisions

- One modular monolith, chosen in [docs/adr/001-architecture.md](docs/adr/001-architecture.md).
- Company identity is an internal id. A domain is not the primary key. Scoring weights live in the industry pack. See [docs/adr/002-identity-and-scoring.md](docs/adr/002-identity-and-scoring.md).
- The LLM extracts structure. Validation, deduplication, budgets, and qualification are deterministic.
- Live mode and demo mode cannot be combined. A missing live credential fails closed and does not fall back to fixtures.
- Fetch policy rejects non-public addresses, pins the accepted address for the direct connection, and checks redirects again. See [docs/SECURITY.md](docs/SECURITY.md) and [docs/adr/005-pinned-live-fetch.md](docs/adr/005-pinned-live-fetch.md).
- The API binds to `127.0.0.1` by default. There is no user authentication. Do not expose this process to the public internet.
- Secrets stay in the environment. `.env` is gitignored. `.env.example` has empty placeholders.

## Quick start

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js, and Docker for PostgreSQL.

```bash
docker compose up -d postgres
```

From `backend/`:

```bash
uv sync --locked
export BUYERSCOUT_DATABASE_URL=postgresql+psycopg://buyerscout:buyerscout@127.0.0.1:5432/buyerscout
uv run alembic upgrade head
BUYERSCOUT_DEMO_MODE=true BUYERSCOUT_LIVE_MODE=false uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On macOS, a checkout under `Documents` or `Desktop` can hide `.venv`. If `import app` fails outside `backend/`, use a non-dot environment path:

```bash
UV_PROJECT_ENVIRONMENT=venv uv sync --locked
ln -sfn venv .venv
```

From `frontend/`:

```bash
npm ci
npm run dev -- --hostname 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000`. The API origin defaults to `http://127.0.0.1:8000`. If the dashboard uses another port, set `BUYERSCOUT_WEB_ORIGIN` to that exact origin before starting the API. CORS is not a wildcard.

Leave demo mode off and the fake search returns no companies. That empty result is valid.

## Optional live-provider configuration

Live research is off unless `BUYERSCOUT_LIVE_MODE=true` and the required credentials are present. Demo mode must be false. Copy names from [.env.example](.env.example). Do not commit real keys.

Tavily and Anthropic are required for live mode. Firecrawl and SAM.gov stay off unless their own flags and keys are set. The operator smoke command is `python -m app.live_smoke`. Its default action is preflight. `check` and `research` are separate commands and require `BUYERSCOUT_LIVE_SMOKE_APPROVED=yes`.

`python -m app.evaluation.live` is a separate evaluation command. It refuses to start unless live mode is on and `BUYERSCOUT_EVALUATION_LIVE_APPROVED=yes`. CI does not call it. Live evaluation has not been executed. Provider behavior is documented in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## Testing and reproducibility

From `backend/`, these commands do not call Tavily, Firecrawl, SAM.gov, Anthropic, or an external website:

```bash
uv run ruff check .
uv run mypy
uv run pytest
uv run python -m app.evaluation --dataset home_appliances_v1 --output /tmp/buyerscout-eval
```

PostgreSQL integration tests run when `BUYERSCOUT_TEST_DATABASE_URL` names loopback database `buyerscout_test`. Create that database on the local server. Do not point the test suite at the application database.

From `frontend/`:

```bash
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

GitHub Actions runs the backend checks, the fixture evaluation, and the dashboard job. The Phase 9 local gate recorded Ruff clean, mypy success on 62 source files, and 307 pytest passes against loopback `buyerscout_test`.

## Known limitations

- Fixture precision is not production precision. Real buyers have not been established.
- The three bounded live runs produced no qualified buyers and no verified commercial claim.
- Firecrawl and SAM.gov are implemented, optional, and not live-verified.
- No price table is checked in, so dollar cost is unknown.
- The 0 ms benchmark latency is the fixture clock, not field latency.
- The task manager is in-process. A restart drops running work. Finished rows remain in PostgreSQL.
- There is no login, and the API is for local use.
- Deterministic deduplication is by registrable domain. One labeled fixture cluster remains two companies.

Interview and resume notes are in [docs/portfolio/PROJECT_SUMMARY.md](docs/portfolio/PROJECT_SUMMARY.md).

## Copyright and usage

Original BuyerScout AI source code is copyright Yuqi Cao. All rights reserved. The terms are in [COPYRIGHT.md](COPYRIGHT.md).

Third-party components keep their own licenses. The vendored Public Suffix List in `backend/app/workflow/public_suffix_list.dat` remains under the Mozilla Public License 2.0. Its notice stays in that file, and the snapshot is identified in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).
