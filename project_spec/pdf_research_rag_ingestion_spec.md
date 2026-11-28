# PDF Research Paper RAG --- Ingestion Backend Specification

**Version:** 1.0\
**Status:** Ready for implementation\
**Scope:** Backend ingestion service only (PDF documents → Pinecone)

------------------------------------------------------------------------

## 1. Project Overview

Build an asynchronous backend service that allows users to upload one or
more PDF research papers. The service stores original PDFs in object
storage, creates ingestion jobs, processes each PDF in a background
worker, extracts and chunks its text, generates embeddings, and indexes
the chunks in Pinecone.

The initial release supports **PDF files only**. Other document formats
and document classification are explicitly out of scope.

### Primary goals

-   Accept multiple PDF files in a single upload request.
-   Store original PDFs in S3-compatible object storage.
-   Process each document asynchronously through a queue.
-   Track document and ingestion-job status.
-   Extract page-level text, chunk it, embed it, and index it in
    Pinecone.
-   Support retries and safe reprocessing without duplicate vectors.
-   Support deleting a document and its indexed vectors.

### Out of scope for this release

-   RAG question-answering and chat endpoints.
-   Retrieval, hybrid search, reranking, and LLM generation.
-   LangGraph orchestration.
-   OCR for scanned/image-only PDFs.
-   DOCX, TXT, HTML, CSV, and other formats.
-   User authentication implementation (but ownership boundaries must be
    designed into the data model).
-   Frontend implementation.

------------------------------------------------------------------------

## 2. Technology Stack

  --------------------------------------------------------------------------
  Layer                   Technology                 Responsibility
  ----------------------- -------------------------- -----------------------
  API                     Python, FastAPI            Upload and document/job
                                                     APIs

  Relational database     PostgreSQL                 Document records, job
                                                     history, status

  ORM/migrations          SQLmodel, Alembic    Persistence and schema
                                                     migrations

  Object storage          AWS S3 (or S3-compatible   Original PDF storage
                          local alternative)         

  Queue/broker            Redis                      Background task broker

  Worker                  Celery                     Asynchronous ingestion
                                                     execution and retries

  PDF loader              LangChain `PyMuPDFLoader`  PDF text extraction

  Document processing     LangChain                  Document objects and
                                                     text splitting

  Embedding model         `openai-modellargeone`   
                                                     embeddings

  Vector database         Pinecone                   Store chunk vectors and
                                                     payload metadata

  Testing                 pytest                     Unit and integration
                                                     tests

  Local environment       Docker Compose             Run PostgreSQL, Redis
                                                     and local dependencies
  --------------------------------------------------------------------------

**LangGraph decision:** Do not use LangGraph in the first ingestion
release. The initial workflow is a predictable sequence and Celery is
sufficient for background execution, retries, and queue management.
Consider LangGraph later if ingestion gains branching, OCR fallback,
human review, or complex recovery paths.

**Embedding decision:** The selected embedding model produces
[]dimensional vectors. The Pinecone index dimension and metric must
match the embedding configuration. Use the same model and preprocessing
for all vectors in a given index.

------------------------------------------------------------------------

## 3. High-Level Architecture

``` text
Client
  |
  | POST /api/v1/documents/upload (multiple PDFs)
  v
FastAPI
  |---- Validate each PDF
  |---- Upload original file to S3
  |---- Create document record in PostgreSQL
  |---- Create ingestion job record
  |---- Enqueue job reference in Redis/Celery
  |
  +--------------------------+
  |                          |
  v                          v
S3 Object Storage        PostgreSQL
(original PDFs)          (documents + jobs)
                             |
                             v
                        Redis / Celery
                             |
                             v
                       Ingestion Worker
                             |
             +---------------+----------------+
             |               |                |
             v               v                v
         Fetch PDF       PyMuPDFLoader     Update status
             |
             v
       Clean extracted text
             |
             v
        Split into chunks
             |
             v
      Generate embeddings
             |
             v
          Pinecone
```

### Important architecture rules

1.  Store PDF binaries in S3, not in Redis or PostgreSQL.
2.  Queue messages contain identifiers and storage references, not file
    contents.
3.  Each uploaded PDF creates its own document record and ingestion job.
4.  Each document is processed independently; one failed PDF must not
    fail the other PDFs in the same upload request.
5.  PostgreSQL is the source of truth for document and job status.
6.  Pinecone stores vectors and retrieval metadata; it is not the source
    of truth for application records.
7.  Retain original PDFs in S3 after successful ingestion so they can be
    reprocessed later. Queue messages are acknowledged/removed after
    successful task completion.

------------------------------------------------------------------------

## 4. Functional Requirements

### FR-01: Multiple PDF upload

-   Provide an endpoint that accepts multiple PDF files using
    `multipart/form-data`.
-   Assign a UUID `document_id` to each file.
-   Validate each file independently.
-   Enforce configurable limits for maximum file size and maximum number
    of files per request.
-   Validate extension, MIME type, PDF signature/magic bytes, and
    whether the PDF can be opened.
-   Reject empty, corrupted, encrypted/password-protected, or
    unsupported PDFs in V1.
-   Return an individual result for each file, including accepted or
    rejected status.
-   A failure for one file must not prevent valid files in the same
    request from being accepted.

### FR-02: Object storage

-   Store each accepted PDF in S3.
-   Generate a unique object key; never trust a client-supplied path.
-   Suggested key:
    `documents/{user_id}/{document_id}/{sanitized_filename}`.
-   Store the S3 bucket and object key in PostgreSQL.
-   Do not make uploaded PDFs publicly accessible.
-   Use short-lived signed URLs only when a future API needs to provide
    download access.
-   Clean up an S3 object if the corresponding database/job creation
    process fails.

### FR-03: Job creation and queueing

For each accepted PDF:

1.  Store the PDF in S3.
2.  Create a document record with status `queued`.
3.  Create an ingestion job record.
4.  Enqueue a Celery task containing `job_id` and `document_id` (or a
    minimal trusted reference).
5.  Return the document and job identifiers to the client.

Use a transactional outbox or another reliable dispatch pattern so a
committed database record cannot be left permanently unqueued if the API
process crashes before publishing the task.

### FR-04: PDF ingestion worker

The worker must:

1.  Load the job and document records from PostgreSQL.
2.  Verify that the document is eligible for ingestion.
3.  Download the PDF from S3 to a temporary worker directory.
4.  Load the PDF with LangChain `PyMuPDFLoader`.
5.  Extract page-level text and page metadata.
6.  Detect empty or unusable extracted content.
7.  Clean text conservatively without changing its meaning.
8.  Split text into chunks.
9.  Generate embeddings in batches.
10. Upsert vectors to Pinecone in batches.
11. Record page count, chunk count, and completion timestamps.
12. Mark the job and document as completed.
13. Remove temporary local files in a `finally` cleanup block.

### FR-05: Document and job status

Document statuses:

-   `uploaded`
-   `queued`
-   `processing`
-   `completed`
-   `failed`
-   `deleting`
-   `deleted`

Job statuses:

-   `queued`
-   `processing`
-   `completed`
-   `failed`
-   `cancelled`

Persist status transitions in PostgreSQL. Do not rely only on Celery's
result backend for application status.

### FR-06: Progress reporting

Track meaningful stages, for example:

-   `downloading`
-   `extracting`
-   `chunking`
-   `embedding`
-   `indexing`
-   `completed`

Where possible, store `total_chunks` and `processed_chunks`. Progress
percentage should be derived from actual work completed. If the total is
not yet known, return a stage without inventing a percentage.

### FR-07: Retry and failure handling

-   Retry transient errors such as temporary S3, network,
    embedding-provider, or Pinecone failures.
-   Use bounded retries with exponential backoff and jitter.
-   Do not retry permanent errors such as invalid or encrypted PDFs.
-   Persist the last error category and a safe error message.
-   Preserve detailed stack traces in application logs, not in public
    API responses.
-   A retry creates a new job attempt/history record or clearly
    increments a persisted attempt counter.
-   Ensure repeated execution does not create duplicate vectors.

### FR-08: Delete document

-   Mark the document as `deleting`.
-   Delete all vectors associated with its `document_id` from Pinecone.
-   Delete the original PDF from S3 according to the product's deletion
    policy.
-   Mark the document as `deleted` after successful cleanup.
-   Make deletion retryable and idempotent.
-   If one storage deletion succeeds and another fails, retain enough
    state to resume cleanup safely.

------------------------------------------------------------------------

## 5. API Specification

Base path: `/api/v1`

### 5.1 Upload documents

**POST** `/documents/upload`

Content type: `multipart/form-data`

Input: - `files`: one or more PDF files.

Example response:

``` json
{
  "message": "Upload processing accepted",
  "documents": [
    {
      "document_id": "uuid-1",
      "filename": "rag-survey.pdf",
      "status": "queued",
      "job_id": "job-uuid-1"
    },
    {
      "document_id": "uuid-2",
      "filename": "transformers.pdf",
      "status": "queued",
      "job_id": "job-uuid-2"
    }
  ],
  "rejected_files": []
}
```

Use HTTP `202 Accepted` when valid files have been accepted for
asynchronous processing. Return per-file validation errors for rejected
files.

### 5.2 List documents

**GET** `/documents`

Support pagination and optional filters: - `status` - `limit` - `cursor`
or `offset`

Only return documents the requesting user is authorized to access.

### 5.3 Get document details

**GET** `/documents/{document_id}`

Return: - document ID - filename - file size - status - page count -
chunk count - created/updated timestamps - latest ingestion job summary

### 5.4 Get job status

**GET** `/jobs/{job_id}`

Example:

``` json
{
  "job_id": "job-uuid-1",
  "document_id": "uuid-1",
  "status": "processing",
  "stage": "embedding",
  "progress": {
    "total_chunks": 120,
    "processed_chunks": 80
  },
  "retry_count": 0,
  "error": null
}
```

### 5.5 Retry failed job

**POST** `/jobs/{job_id}/retry`

-   Only allow retry when the relevant job/document is in a retryable
    failed state.
-   Create or record a new attempt.
-   Return the new/current job identifier and queued status.
-   Prevent concurrent duplicate retries.

### 5.6 Delete document

**DELETE** `/documents/{document_id}`

-   Authorize ownership.
-   Start idempotent cleanup.
-   Return an accepted/deleting response if cleanup is asynchronous.

### API conventions

-   Use Pydantic request/response schemas.
-   Use consistent error response structures.
-   Validate UUIDs and pagination inputs.
-   Do not expose S3 credentials, internal object paths, stack traces,
    or provider secrets.
-   Add authentication and ownership checks before exposing the service
    beyond local development.

------------------------------------------------------------------------

## 6. Database Schema

### 6.1 `documents`

  Column             Type                Notes
  ------------------ ------------------- --------------------------
  `id`               UUID                Primary key
  `user_id`          UUID                Owner/tenant reference
  `filename`         VARCHAR             Original filename
  `storage_bucket`   VARCHAR             S3 bucket
  `storage_key`      TEXT                Unique object key
  `file_size`        BIGINT              Bytes
  `file_hash`        VARCHAR(64)         SHA-256
  `status`           VARCHAR             Document lifecycle state
  `total_pages`      INTEGER, nullable   Extracted page count
  `total_chunks`     INTEGER, nullable   Indexed chunk count
  `created_at`       TIMESTAMP           Creation time
  `updated_at`       TIMESTAMP           Last update

Recommended constraints/indexes: - Primary key on `id`. - Index on
`(user_id, created_at)`. - Index on `(user_id, status)`. - Unique
constraint on storage key. - Store SHA-256 for integrity and optional
duplicate detection; do not silently deduplicate across users.

### 6.2 `ingestion_jobs`

  Column               Type                  Notes
  -------------------- --------------------- ----------------------------
  `id`                 UUID                  Primary key
  `document_id`        UUID                  Foreign key to documents
  `status`             VARCHAR               Job lifecycle state
  `stage`              VARCHAR, nullable     Current processing stage
  `retry_count`        INTEGER               Attempt count
  `total_chunks`       INTEGER, nullable     Known chunk count
  `processed_chunks`   INTEGER               Indexed chunk count
  `error_code`         VARCHAR, nullable     Stable internal error code
  `error_message`      TEXT, nullable        Sanitized error summary
  `started_at`         TIMESTAMP, nullable   Start time
  `completed_at`       TIMESTAMP, nullable   Completion time
  `created_at`         TIMESTAMP             Creation time
  `updated_at`         TIMESTAMP             Last update

Use a foreign key from `ingestion_jobs.document_id` to `documents.id`.
Keep job history rather than overwriting all evidence of previous
attempts.

### 6.3 Transactional outbox (recommended)

Add an `outbox_events` table or equivalent reliable dispatch mechanism.
The API transaction writes the document, job, and outbox event together.
A dispatcher publishes pending events to Celery and marks them
dispatched. This closes the database-commit/queue-publish failure gap.

------------------------------------------------------------------------

## 7. PDF Processing Specification

### Loader

Use LangChain `PyMuPDFLoader` from the `langchain-community` integration
package.

Expected output: page-level LangChain `Document` objects containing: -
`page_content` - source file metadata - page number metadata (normalize
to a consistent zero-based or one-based convention in the application)

### Text cleaning

-   Normalize line endings and repeated whitespace.
-   Remove clearly irrelevant extraction artifacts conservatively.
-   Preserve paragraphs, equations, headings, references, and meaningful
    punctuation.
-   Do not remove content solely because it looks technical.
-   Record pages with no extractable text.
-   If a PDF appears image-only/scanned, mark it as unsupported in V1
    and report that OCR is not yet supported.

### Chunking

Initial configuration (tunable through settings): - Chunk size:
approximately 1,000 tokens. - Chunk overlap: approximately 150 tokens. -
Prefer a token-aware splitter where practical. - Use
`RecursiveCharacterTextSplitter` as an initial baseline if a token-aware
splitter is not configured. - Preserve `document_id`, `filename`, page
number(s), and chunk index in metadata. - Avoid combining unrelated
pages when page-level citation accuracy is required. If chunks span
pages, preserve the complete page range.

### Embeddings

-   Initial model: `BAAI/bge-small-en-v1.5`.
-   Dimension: 384.
-   Normalize embeddings consistently.
-   Use the model's recommended query/document prefixes if applicable to
    the selected implementation.
-   Batch embedding calls and handle provider/model errors.
-   Pin model identifier and version/configuration in environment/config
    so future model changes are deliberate.

### Pinecone indexing

Create/configure an index with: - Name: configurable,
e.g. `research-paper-index`. - Vector dimension: `384`. - Metric:
`cosine`. - Vector type: dense. - Namespace: per tenant/user if
multi-tenant isolation is required.

Each vector record must include: - deterministic vector ID - embedding
values - `document_id` - `filename` - `page_number` or page range -
`chunk_index` - `text` - `category` (initially a fixed value such as
`research_paper`) - optional source URL if known

Use deterministic IDs such as
`{document_id}_{page_number}_{chunk_index}`. Upsert in bounded batches
and record successful progress. Ensure metadata size limits are
respected; if chunk text is too large for metadata limits, store text
separately and keep a reference.

------------------------------------------------------------------------

## 8. Suggested Project Structure

``` text
research-paper-rag/
├── app/
│   ├── main.py
│   ├── api/
│   │   └── v1/
│   │       ├── documents.py
│   │       └── jobs.py
│   ├── core/
│   │   ├── config.py
│   │   └── logging.py
│   ├── db/
│   │   ├── database.py
│   │   ├── models.py
│   │   └── migrations/
│   ├── schemas/
│   │   ├── document.py
│   │   └── job.py
│   ├── services/
│   │   ├── storage_service.py
│   │   └── pinecone_service.py
│   ├── ingestion/
│   │   ├── pdf_loader.py
│   │   ├── text_cleaner.py
│   │   ├── chunker.py
│   │   ├── embedding_service.py
│   │   └── pipeline.py
│   ├── workers/
│   │   ├── celery_app.py
│   │   ├── tasks.py
│   │   └── outbox_dispatcher.py
│   └── utils/
│       └── file_validator.py
├── tests/
│   ├── unit/
│   └── integration/
├── scripts/
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

------------------------------------------------------------------------

## 9. Configuration and Secrets

Provide `.env.example` with placeholders only:

``` env
APP_ENV=local
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/research_rag
REDIS_URL=redis://localhost:6379/0

AWS_REGION=your-region
S3_BUCKET_NAME=your-bucket
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=

PINECONE_API_KEY=
PINECONE_INDEX_NAME=research-paper-index

EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
EMBEDDING_DIMENSION=384

MAX_UPLOAD_FILES=10
MAX_FILE_SIZE_MB=25
CHUNK_SIZE=1000
CHUNK_OVERLAP=150
```

Use IAM roles or workload identity in deployed environments rather than
long-lived AWS keys where possible. Never commit `.env` or credentials.

------------------------------------------------------------------------

## 10. Security and Reliability Requirements

-   Validate actual file contents, not only filename or MIME type.
-   Configure file-size, file-count, request-timeout, and
    worker-resource limits.
-   Use randomized storage keys and private buckets.
-   Protect against path traversal and unsafe filenames.
-   Treat uploaded PDFs as untrusted input; keep parser dependencies
    patched and isolate worker resources.
-   Enforce user/tenant authorization on every document and job
    endpoint.
-   Do not expose internal exception details to clients.
-   Use bounded retries, backoff, and dead-letter/failed-job handling.
-   Make ingestion and deletion idempotent.
-   Avoid logging document contents, credentials, or sensitive metadata.
-   Configure retention and deletion policies for original PDFs and
    logs.

------------------------------------------------------------------------

## 11. Observability

Log structured events with: - `request_id` - `user_id` (or tenant ID) -
`document_id` - `job_id` - processing stage - duration - page count -
chunk count - retry attempt - error code

Track: - upload success/failure count - queue wait time - ingestion
duration - PDF extraction failures - embedding failures - Pinecone
upsert failures - retry count - indexed chunks per document

------------------------------------------------------------------------

## 12. Testing Requirements

### Unit tests

-   PDF signature and size validation.
-   Invalid, empty, corrupted, and encrypted PDF handling.
-   Text cleaning.
-   Chunking and metadata preservation.
-   Deterministic vector ID generation.
-   Status transition validation.

### Integration tests

-   Upload multiple PDFs.
-   Confirm S3 object creation.
-   Confirm document/job database records.
-   Confirm task dispatch.
-   Run a worker against a test PDF.
-   Confirm vectors are upserted to a test Pinecone index or mocked
    adapter.
-   Confirm job completion and progress.
-   Retry after a simulated transient failure.
-   Confirm retry does not duplicate vectors.
-   Delete document and confirm vector/object cleanup.

Use mocks for external services in unit tests. Keep a small set of real
integration tests for S3-compatible storage and Pinecone in a controlled
environment.

------------------------------------------------------------------------

## 13. Acceptance Criteria

The ingestion backend is ready when:

1.  A request can upload multiple valid PDFs.
2.  Invalid files are rejected individually with clear reasons.
3.  Every accepted PDF is stored privately in S3.
4.  Each accepted PDF has a PostgreSQL document record and ingestion
    job.
5.  Jobs are processed asynchronously by Celery workers.
6.  PDF text is extracted with page metadata.
7.  Text is split into chunks with traceable metadata.
8.  Embeddings have the configured 384 dimensions.
9.  Chunks are upserted into Pinecone with deterministic IDs.
10. Document and job statuses reflect actual processing outcomes.
11. Transient failures can be retried safely.
12. Reprocessing does not create duplicate vector IDs.
13. Deleting a document removes its vectors and stored PDF, subject to
    the deletion workflow.
14. Automated tests cover validation, ingestion, retry, and deletion.
15. Secrets are not committed or returned in API responses.

------------------------------------------------------------------------

## 14. Implementation Milestones

### Milestone 1 --- Project foundation

-   Initialize FastAPI project.
-   Configure settings and environment variables.
-   Set up PostgreSQL, SQLAlchemy, and Alembic.
-   Add health endpoint.
-   Add Docker Compose for local dependencies.

**Exit condition:** API starts, database connection works, and
migrations run.

### Milestone 2 --- Upload and storage

-   Implement PDF validation.
-   Implement S3 storage adapter.
-   Implement multi-file upload endpoint.
-   Create document records.
-   Add upload tests.

**Exit condition:** Multiple PDFs can be uploaded and retrieved from
private object storage.

### Milestone 3 --- Queue and job tracking

-   Configure Redis and Celery.
-   Add ingestion job model.
-   Add reliable job dispatch/outbox.
-   Implement job status endpoint.
-   Start worker process.

**Exit condition:** Upload creates jobs and workers receive them
asynchronously.

### Milestone 4 --- PDF ingestion

-   Implement PyMuPDFLoader.
-   Implement cleaning and chunking.
-   Implement embedding service.
-   Add pipeline unit tests.

**Exit condition:** A PDF can be converted into chunks with page
metadata and embeddings.

### Milestone 5 --- Pinecone indexing

-   Configure Pinecone index.
-   Implement batch upsert.
-   Add deterministic IDs and metadata.
-   Implement progress tracking.
-   Implement vector deletion by document ID.

**Exit condition:** A document's chunks are searchable in Pinecone and
can be deleted by document ID.

### Milestone 6 --- Reliability and completion

-   Add bounded retries and error classification.
-   Implement retry endpoint.
-   Implement full document deletion workflow.
-   Add integration tests and operational documentation.

**Exit condition:** Acceptance criteria pass.

------------------------------------------------------------------------

## 15. Engineering Constraints and Decisions

-   Do not process PDFs synchronously inside FastAPI request handlers.
-   Do not put PDF bytes in Redis messages.
-   Do not use Pinecone as the application database.
-   Do not add LangGraph solely to orchestrate a linear pipeline in V1.
-   Do not implement OCR or non-PDF formats in this release.
-   Do not assume all PDFs contain extractable text.
-   Do not mark a document completed until all expected chunks have been
    successfully indexed.
-   Use adapters/interfaces for object storage, embeddings, and vector
    database so providers can be replaced or mocked in tests.
-   Keep ingestion separate from the future retrieval and chat
    application.

------------------------------------------------------------------------

## 16. Definition of Done

The first release is complete when a user can upload multiple PDF
research papers, receive document and job identifiers immediately,
observe asynchronous processing status, and verify that all extracted
chunks are stored in Pinecone with document and page metadata. Failed
jobs can be retried safely, and documents can be deleted with their
associated vectors and original files.
