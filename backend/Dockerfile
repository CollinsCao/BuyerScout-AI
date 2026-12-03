FROM python:3.12.16-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

WORKDIR /srv/buyerscout

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/srv/buyerscout/.venv \
    PATH="/srv/buyerscout/.venv/bin:${PATH}"

# Build from the repository root so the industry pack is in the image:
# docker build -f backend/Dockerfile .
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY backend/app ./app
COPY config/industries ./config/industries
ENV BUYERSCOUT_INDUSTRY_PACK_DIR=/srv/buyerscout/config/industries
RUN uv sync --locked --no-dev

EXPOSE 8000

# The process listens on all container interfaces. Publish the port to
# 127.0.0.1 only, as docker-compose.yml does for PostgreSQL.
CMD ["uv", "run", "--no-dev", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
