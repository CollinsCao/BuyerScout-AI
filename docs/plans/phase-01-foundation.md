# Phase 1 — Foundation

Status: Review fixes applied on 2026-12-02. Awaiting merge.
Last updated: 2026-12-02.

## Goal

Create a Python 3.12 modular-monolith skeleton that boots a local FastAPI process, reports health, and passes formatting, type, and unit checks without external services.

## In scope

- `backend/` Python project named `buyerscout`.
- FastAPI application object at `app.main:app`.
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

## Host

Phase 1 was verified with Python 3.12.16 and uv 0.13.10. The API image and CI also target Python 3.12. The test suite does not start Docker.

## Files added

```text
backend/pyproject.toml
backend/uv.lock
backend/.python-version
backend/Dockerfile
backend/.dockerignore
backend/app/__init__.py
backend/app/main.py
backend/app/api/__init__.py
backend/app/api/health.py
backend/app/core/__init__.py
backend/app/core/config.py
backend/app/core/logging.py
backend/tests/conftest.py
backend/tests/test_health.py
backend/tests/test_readiness.py
backend/tests/test_config.py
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
| `BUYERSCOUT_LIVE_MODE` | `false` |

`/ready` uses a short PostgreSQL probe only when the database URL is set. An unset URL returns `database: not_configured`. A failed probe returns `database: unreachable`. A successful probe returns `database: ok`. The required Phase 1 unit test covers the unset URL and does not open a socket.

## Implementation sequence

1. Re-read this plan, the architecture settings section, and `AGENTS.md`.
2. Add failing tests for health, the unconfigured ready response, and secret-free log output.
3. Add the package, settings, logger, and FastAPI routes that make those tests pass.
4. Add Ruff, mypy, the Docker files, `.env.example`, `.gitignore`, and the CI workflow.
5. Run the verification commands on Python 3.12 and record the real results in the README.
6. Stop. Do not start Phase 2 in the same change unless the user explicitly expands the phase.

## Verification

The first pytest run, before the `app` package existed, failed during collection:

`ModuleNotFoundError: No module named 'app'`

Exit code 4. No tests ran.

After implementation, from `backend/` on 2026-12-02:

| Command | Result |
| --- | --- |
| `uv sync --locked` | Installed the locked environment on Python 3.12.16 |
| `uv run pytest` | 20 passed |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | No issues in 7 source files |
| `git diff --check` | No whitespace errors |
| `docker compose config --quiet` | Configuration parsed |

The review removed `pythonpath` and `mypy_path`. On this Mac the repository is under `Documents`, so macOS marks `.venv` contents hidden and Python 3.12 skips the editable `.pth` file. Checks use `UV_PROJECT_ENVIRONMENT=venv` with `.venv` linked to `venv`. `tests/test_install.py` imports `app` from a temporary directory with `PYTHONSAFEPATH=1`.

CI runs `uv sync --locked`, `uv run pytest`, `uv run ruff check .`, and `uv run mypy` on Python 3.12. It uses `actions/checkout@v5` and `astral-sh/setup-uv@v10.4.1`, both of which declare the Node.js 24 runtime. The uv version input is `0.13.10`, matching the API image. CI does not run Docker Compose and it does not set provider credentials.

A process started from `/tmp` with the project interpreter, bound to `127.0.0.1:8765`, returned HTTP 200 from `GET /health` and HTTP 503 `not_configured` from `GET /ready`. The process was stopped afterward. The image was not built, and PostgreSQL was not started.

## Acceptance criteria

1. The repository contains only the Phase 1 foundation slice from `docs/ARCHITECTURE.md`, plus the existing planning documents. Phase 1 does not add discovery, scoring, LLM, provider, or frontend code.
2. The API targets Python 3.12. `GET /health` returns HTTP 200 and `{"status":"ok","service":"buyerscout-api","version":"0.1.0"}` without opening a database connection or calling an external provider.
3. `GET /ready` returns HTTP 503 and `{"status":"unavailable","database":"not_configured"}` when `BUYERSCOUT_DATABASE_URL` is unset. A unit test covers that response without Docker and without network access.
4. Settings load from the environment. `.env.example` lists `BUYERSCOUT_ENVIRONMENT`, `BUYERSCOUT_LOG_LEVEL`, `BUYERSCOUT_DATABASE_URL`, `BUYERSCOUT_BIND_HOST`, `BUYERSCOUT_BIND_PORT`, and `BUYERSCOUT_LIVE_MODE`, and contains no secrets. `.env` is listed in `.gitignore`. `BUYERSCOUT_LIVE_MODE` defaults to false.
5. From `backend/`, `uv sync --locked`, `uv run pytest`, `uv run ruff check .`, and `uv run mypy` finish with zero errors.
6. GitHub Actions runs those commands on Python 3.12 and does not define Tavily, Firecrawl, SAM.gov, or Anthropic credentials.
7. `docker-compose.yml` defines PostgreSQL 16 and the test suite does not start it.
8. Log lines are JSON objects on stdout. A test shows a log record does not contain a sample secret placed in the environment.
9. README states the Phase 1 commands and states that buyer research is not implemented.
10. The Phase 1 tree contains no Redis, Celery, pgvector, AWS, or Next.js application.
