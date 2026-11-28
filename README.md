# Research RAG PDF Ingestion

Backend service for validating, storing, chunking, embedding, and indexing PDF research papers.

## Run locally

```powershell
docker compose up -d
copy .env.example .env
uv sync --extra dev
uv run alembic upgrade head  # for a fresh database
uv run uvicorn app.main:app --reload
```

If this database was already initialized by an earlier app version, do not run the fresh-database migration command first. That earlier version created the tables directly, so Alembic needs to be baselined once after confirming the existing schema matches the initial migration:

```powershell
uv run alembic stamp head
```

`stamp` only records the current migration revision; it does not create, alter, or delete application tables or rows. After baselining, future schema changes use `uv run alembic upgrade head`.

Start the worker in one terminal:

```powershell
uv run celery -A app.workers.celery_app.celery_app worker --pool=solo --loglevel=INFO
```

Start the outbox scheduler in a second terminal:

```powershell
uv run celery -A app.workers.celery_app.celery_app beat --loglevel=INFO
```

The local configuration uses private local file storage and an in-memory vector adapter. Set `AWS_*`, `PINECONE_*`, and production database settings for deployed environments.
Install the real BGE embedding runtime with `uv sync --extra dev --extra embeddings`; deploy with `APP_ENV` set to a non-local value to use it instead of the deterministic local adapter.
The Pinecone index must already exist with dimension `384` and cosine metric.

## API

- `POST /api/v1/documents/upload`
- `GET /api/v1/documents`
- `GET /api/v1/documents/{document_id}`
- `DELETE /api/v1/documents/{document_id}`
- `GET /api/v1/jobs/{job_id}`
- `POST /api/v1/jobs/{job_id}/retry`
- `GET /health`

For local ownership boundaries, pass `X-User-ID` as a UUID. This header is only a development tenant selector, not authentication; do not expose the API publicly until real authentication is added.

The local adapter uses deterministic placeholder embeddings and an in-memory vector index. It is for local workflow checks only; production ingestion requires the configured embedding model and Pinecone.

## Tests

```powershell
uv run python -m pytest tests/unit tests/integration -q
```