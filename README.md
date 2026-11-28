# lendflow-api

The LendFlow backend as a **FastAPI modular monolith** — a rewrite of the original four Java
Spring services into one deployable Python application. One database (Neon serverless Postgres),
native JWT authentication, and Postgres-based events (transactional outbox + in-process dispatch)
in place of Keycloak and Kafka.

> Rewrite in progress. **Phase 0 (foundations)** is in place: configuration, database, security,
> errors, correlation, idempotency, rate limiting, events, storage, business date, and the finance
> primitives. Domain endpoints land phase by phase — see `docs` / the plan.

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- A Postgres database for running the server (Neon recommended). Tests use in-memory SQLite.

## Setup

```bash
uv sync --extra dev
cp .env.example .env        # then fill in DATABASE_URL and JWT_SECRET
```

Secrets (`DATABASE_URL`, `JWT_SECRET`, `STORAGE_SECRET_KEY`) come from the environment only; nothing
sensitive is committed. In `APP_ENV=dev` an ephemeral JWT secret is generated if none is set.

## Run

```bash
uv run fastapi dev          # http://127.0.0.1:8000  (entrypoint from pyproject.toml)
```

In development the schema is created automatically on boot. In production run migrations first:

```bash
uv run alembic upgrade head
```

Health check: `GET /health` → `{ "status": "ok", "businessDate": "..." }`.

## Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest
```

## Layout

```
lendflow/
  main.py          app factory, middleware stack, lifespan
  core/            shared platform code (the port of Java platform-common)
  domains/         customer | banker | loan | lab  (added per phase)
  models/          SQLModel tables
alembic/           migrations (Neon Postgres)
contracts/events/  JSON Schema per event, shared with the original contracts
tests/             pytest + httpx
```
