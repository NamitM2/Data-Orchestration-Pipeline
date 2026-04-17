# Data Orchestration Pipeline

FastAPI service that accepts CSV or JSON datasets, processes each record through a LangGraph-based profile enrichment workflow, and returns transformed CSV or JSON output.

## Features

- Async FastAPI endpoints for multipart file upload and streaming output
- JWT middleware with dependency-based user injection
- Stateful LangGraph pipeline with validation, routing, transformation, dead-letter handling, and aggregation
- Optional dead-letter persistence through SQLAlchemy async repositories
- Unit tests for graph routing logic and API authentication
- GitHub Actions workflow for linting and tests

## Run locally

```bash
python -m venv .venv
. .venv/Scripts/activate
pip install -e .[dev]
uvicorn app.main:app --reload
```

### Token

Use the seeded demo credentials:

- `username`: `admin`
- `password`: `changeme`

Request a token:

```bash
curl -X POST http://127.0.0.1:8000/token \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"admin\",\"password\":\"changeme\"}"
```

## Input schema

Expected CSV headers or JSON keys:

- `first_name`
- `last_name`
- `email`

## Dead-letter persistence

Set `DATABASE_URL` to an async SQLAlchemy URL to persist dead-letter records.

Examples:

- PostgreSQL: `postgresql+asyncpg://postgres:postgres@localhost:5432/pipeline`
- SQLite: `sqlite+aiosqlite:///./pipeline.db`

If `DATABASE_URL` is not configured, failed rows are still returned in the output but are not persisted.
