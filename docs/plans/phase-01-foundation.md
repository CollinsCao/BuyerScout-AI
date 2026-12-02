# Phase 1 — Foundation

Status: Proposed. Not started. Do not implement until the user approves Phase 1.
Last updated: 2026-12-01.

## Goal

Create a Python 3.12 modular-monolith skeleton that boots a local FastAPI process, reports health, and passes formatting, type, and unit checks without external services.

## In scope

- `backend/` Python project named `buyerscout`.
- FastAPI application object at `buyerscout.main:app`.
- `GET /health` and `GET /ready`.
- Environment settings and JSON logging.
- `Dockerfile` based on Python 3.12, and a root `docker-compose.yml` for PostgreSQL 16.
- `.env.example`, `.gitignore`, Ruff, mypy, pytest, and GitHub Actions.
- README notes that say how to run the Phase 1 checks and that research is not implemented.

## Out of scope

- SQLAlchemy models, Alembic migrations, and industry packs.
- Provider clients, LangGraph, LLM calls, and scoring.
- The Next.js application.
- Redis, Celery, pgvector, and AWS.
- Starting Docker, installing packages in Phase 0, or calling a paid API.
- Git init, commit, and push unless the user asks for them separately.

## Host gap

The Phase 0 machine has Python 3.13.7 on `PATH` and does not have `python3.12`. Homebrew also exposes a 3.14 binary. Phase 1 verification uses a Python 3.12 interpreter in CI and in the API image. Local `pytest` on 3.13 does not satisfy the phase. The first implementation step, after approval, is to make Python 3.12 available without changing the project standard to 3.13.

The Docker daemon was not verified in Phase 0. The test suite must not depend on it.

## Files to add

```text
backend/pyproject.toml
backend/Dockerfile
backend/src/buyerscout/__init__.py
backend/src/buyerscout/main.py
backend/src/buyerscout/api/health.py
backend/src/buyerscout/core/settings.py
backend/src/buyerscout/core/logging.py
backend/tests/test_health.py
backend/tests/test_ready.py
backend/tests/test_logging.py
docker-compose.yml
.env.example
.gitignore
.github/workflows/ci.yml
```

Update `README.md` with the commands that were actually run. Leave the planning documents in place.

Package version is `0.1.0`. The Compose database name, user, and local password are `buyerscout`, bound to localhost. That password is a local default only.

Settings and defaults:

| Variable | Default |
| --- | --- |
| `BUYERSCOUT_ENVIRONMENT` | `local` |
| `BUYERSCOUT_LOG_LEVEL` | `INFO` |
| `BUYERSCOUT_DATABASE_URL` | unset |
| `BUYERSCOUT_BIND_HOST` | `127.0.0.1` |
| `BUYERSCOUT_BIND_PORT` | `8000` |

`/ready` uses a short PostgreSQL probe only when the database URL is set. An unset URL returns `database: not_configured`. A failed probe returns `database: unreachable`. A successful probe returns `database: ok`. The required Phase 1 unit test covers the unset URL and does not open a socket.

## Implementation sequence

1. Re-read this plan, the architecture settings section, and `AGENTS.md`.
2. Add failing tests for health, the unconfigured ready response, and secret-free log output.
3. Add the package, settings, logger, and FastAPI routes that make those tests pass.
4. Add Ruff, mypy, the Docker files, `.env.example`, `.gitignore`, and the CI workflow.
5. Run the verification commands on Python 3.12 and record the real results in the README.
6. Stop. Do not start Phase 2 in the same change unless the user explicitly expands the phase.

## Verification commands

Run these from `backend/` after the Python 3.12 environment for this project exists:

```text
pytest
ruff check .
mypy
```

CI uses `python-version: "3.12"` and the same three commands. It does not run Docker Compose and it does not set provider credentials.

## Acceptance criteria

1. The repository contains only the Phase 1 foundation slice from `docs/ARCHITECTURE.md`, plus the existing planning documents. Phase 1 does not add discovery, scoring, LLM, provider, or frontend code.
2. The API targets Python 3.12. `GET /health` returns HTTP 200 and `{"status":"ok","service":"buyerscout-api","version":"0.1.0"}` without opening a database connection or calling an external provider.
3. `GET /ready` returns HTTP 503 and `{"status":"unavailable","database":"not_configured"}` when `BUYERSCOUT_DATABASE_URL` is unset. A unit test covers that response without Docker and without network access.
4. Settings load from the environment. `.env.example` lists `BUYERSCOUT_ENVIRONMENT`, `BUYERSCOUT_LOG_LEVEL`, `BUYERSCOUT_DATABASE_URL`, `BUYERSCOUT_BIND_HOST`, and `BUYERSCOUT_BIND_PORT` and contains no secrets. `.env` is listed in `.gitignore`.
5. From `backend/`, `pytest`, `ruff check .`, and `mypy` finish with zero errors.
6. GitHub Actions runs those three commands on Python 3.12 and does not define Tavily, Firecrawl, SAM.gov, or Anthropic credentials.
7. `docker-compose.yml` defines PostgreSQL 16 and the test suite does not start it.
8. Log lines are JSON objects on stdout. A test shows a log record does not contain a sample secret placed in the environment.
9. README states the Phase 1 commands and states that buyer research is not implemented.
10. The Phase 1 tree contains no Redis, Celery, pgvector, AWS, or Next.js application.
