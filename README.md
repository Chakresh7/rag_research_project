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

The local configuration stores PDFs in private local file storage and vectors in a persistent FAISS index at `storage/faiss/research-paper.index`. Set `VECTOR_STORE=pinecone` to use the Pinecone adapter instead. Set `AWS_*`, `PINECONE_*`, and production database settings for deployed environments.
Install the real BGE embedding runtime with `uv sync --extra dev --extra embeddings`; deploy with `APP_ENV` set to a non-local value to use it instead of the deterministic local adapter.
FAISS normalizes vectors and uses inner product for cosine similarity. Its index and metadata are stored together locally. The Pinecone index must already exist with the configured embedding dimension and cosine metric.

PDF ingestion preserves page-level text and extracts tables as JSON under the document's storage prefix. Captioned figures are rendered as PNG crops, including vector artwork, while uncaptioned embedded images are retained as separate assets. Tables and image descriptions are added to searchable page text, while asset keys and image summaries are retained in vector metadata. Pages containing images require `OPENAI_API_KEY`; `OPENAI_VISION_MODEL` defaults to `gpt-4o-mini`. Image content is sent to OpenAI for descriptions. Deleting a document removes its original PDF and all derived page assets.

## API

- `POST /api/v1/documents/upload`
- `GET /api/v1/documents`
- `GET /api/v1/documents/{document_id}`
- `DELETE /api/v1/documents/{document_id}`
- `GET /api/v1/jobs/{job_id}`
- `POST /api/v1/jobs/{job_id}/retry`
- `GET /health`

For local ownership boundaries, pass `X-User-ID` as a UUID. This header is only a development tenant selector, not authentication; do not expose the API publicly until real authentication is added.

Local embeddings remain deterministic placeholders for workflow testing; install the embeddings extra and configure a real model before evaluating search relevance.

## Tests

```powershell
uv run python -m pytest tests/unit tests/integration -q
```