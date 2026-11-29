# Graph Report - research_rag  (2026-11-28)

## Corpus Check
- Corpus is ~9,284 words - fits in a single context window. You may not need a graph.

## Summary
- 274 nodes · 573 edges · 18 communities (12 shown, 6 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 37 edges (avg confidence: 0.91)
- Token cost: not captured (semantic extraction usage metadata was unavailable)

## Community Hubs (Navigation)
- Job API and retries
- Settings and embeddings
- Document API
- Persistent FAISS
- PDF ingestion pipeline
- File storage adapters
- RAG research concepts
- Application and migrations
- Local Docker infrastructure
- Vector-store adapters
- Configuration
- Python dependencies
- Project documentation
- Python package metadata

## God Nodes (most connected - your core abstractions)
1. `FaissVectorAdapter` - 19 edges
2. `Document` - 17 edges
3. `upload_documents()` - 16 edges
4. `ingest_document()` - 16 edges
5. `get_settings()` - 14 edges
6. `IngestionJob` - 11 edges
7. `OutboxEvent` - 11 edges
8. `run_ingestion()` - 11 edges
9. `retry_job()` - 10 edges
10. `get_storage()` - 10 edges

## Surprising Connections (you probably didn't know these)
- `RAG Retrieval and Chat` --semantically_similar_to--> `Retrieval-Augmented Generation (RAG)`  [INFERRED] [semantically similar]
  project_spec/pdf_research_rag_ingestion_spec.md → 2005.11401v4.pdf
- `Pinecone Vector Index` --semantically_similar_to--> `Non-Parametric Memory`  [INFERRED] [semantically similar]
  project_spec/pdf_research_rag_ingestion_spec.md → 2005.11401v4.pdf
- `test_upload_accepts_pdf_and_creates_records()` --uses--> `Document`  [INFERRED]
  tests/integration/test_upload.py → app/db/models.py
- `test_upload_accepts_pdf_and_creates_records()` --uses--> `IngestionJob`  [INFERRED]
  tests/integration/test_upload.py → app/db/models.py
- `test_upload_accepts_pdf_and_creates_records()` --uses--> `OutboxEvent`  [INFERRED]
  tests/integration/test_upload.py → app/db/models.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Asynchronous PDF Ingestion and Indexing Flow** — project_spec_pdf_research_rag_ingestion_spec_pdf_validation, project_spec_pdf_research_rag_ingestion_spec_pymupdf_page_extraction, project_spec_pdf_research_rag_ingestion_spec_page_aware_chunking, project_spec_pdf_research_rag_ingestion_spec_bge_embeddings, project_spec_pdf_research_rag_ingestion_spec_pinecone_vector_index [EXTRACTED 1.00]
- **RAG Model Components** — 2005_11401v4_parametric_memory, 2005_11401v4_non_parametric_memory, 2005_11401v4_rag_sequence_model, 2005_11401v4_rag_token_model [EXTRACTED 1.00]

## Communities (18 total, 6 thin omitted)

### Community 0 - "Job API and retries"
Cohesion: 0.10
Nodes (16): get_job(), get_user_id(), retry_job(), create_db_and_tables(), get_session(), IngestionJob, OutboxEvent, utcnow() (+8 more)

### Community 1 - "Settings and embeddings"
Cohesion: 0.12
Nodes (16): get_settings(), PermanentConfigurationError, DocumentStatus, JobStatus, DeterministicEmbeddingAdapter, EmbeddingAdapter, SentenceTransformerEmbeddingAdapter, get_storage() (+8 more)

### Community 2 - "Document API"
Cohesion: 0.16
Nodes (17): delete_document(), get_document(), get_user_id(), list_documents(), upload_documents(), Document, DocumentDetail, DocumentListResponse (+9 more)

### Community 3 - "Persistent FAISS"
Cohesion: 0.17
Nodes (8): _exclusive_file_lock(), FaissVectorAdapter, _lock_for(), test_faiss_delete_by_document_keeps_other_documents(), test_faiss_normalizes_vectors_for_cosine_search(), test_faiss_persists_vectors_and_is_idempotent(), test_faiss_rejects_vectors_with_wrong_dimension(), vector()

### Community 4 - "PDF ingestion pipeline"
Cohesion: 0.16
Nodes (11): chunk_documents(), load_pdf_pages(), run_ingestion(), sanitize_filename(), TransientIngestionError, UnsupportedPDFError, clean_text(), deterministic_vector_id() (+3 more)

### Community 5 - "File storage adapters"
Cohesion: 0.13
Nodes (3): LocalStorageAdapter, S3StorageAdapter, StorageAdapter

### Community 6 - "RAG research concepts"
Cohesion: 0.12
Nodes (15): BART, Dense Passage Retrieval, Non-Parametric Memory, Parametric Memory, RAG-Sequence Model, RAG-Token Model, Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks, BGE Small English Embeddings (+7 more)

### Community 7 - "Application and migrations"
Cohesion: 0.13
Nodes (5): configure_logging(), upgrade(), custom_openapi(), health(), lifespan()

### Community 8 - "Local Docker infrastructure"
Cohesion: 0.13
Nodes (14): POSTGRES_DB, POSTGRES_PASSWORD, POSTGRES_USER, environment, image, ports, volumes, image (+6 more)

### Community 9 - "Vector-store adapters"
Cohesion: 0.20
Nodes (3): InMemoryVectorAdapter, PineconeAdapter, VectorAdapter

### Community 11 - "Python dependencies"
Cohesion: 0.29
Nodes (7): Celery, FAISS CPU, FastAPI, LangChain Community, Pinecone Python SDK, PyMuPDF4LLM, Pinned Python Runtime Requirements

### Community 12 - "Project documentation"
Cohesion: 0.40
Nodes (5): Celery Background Worker, Document Ingestion API, Research RAG PDF Ingestion, Persistent FAISS Index, Pinecone Adapter

## Knowledge Gaps
- **18 isolated node(s):** `research-rag`, `Document Ingestion API`, `Celery Background Worker`, `PDF Validation`, `PyMuPDF Page-Level Text Extraction` (+13 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 86 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **6 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `FaissVectorAdapter` connect `Persistent FAISS` to `Vector-store adapters`, `Settings and embeddings`?**
  _High betweenness centrality (0.084) - this node is a cross-community bridge._
- **Are the 8 inferred relationships involving `Document` (e.g. with `delete_document()` and `get_document()`) actually correct?**
  _`Document` has 8 INFERRED edges - model-reasoned connections that need verification._
- **What connects `research-rag`, `Document Ingestion API`, `Celery Background Worker` to the rest of the system?**
  _18 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Job API and retries` be split into smaller, more focused modules?**
  _Cohesion score 0.10121951219512196 - nodes in this community are weakly interconnected._
- **Why does `Document` connect `Document API` to `Job API and retries`, `Settings and embeddings`, `PDF ingestion pipeline`?**
  _High betweenness centrality (0.055) - this node is a cross-community bridge._
- **Are the 7 inferred relationships involving `ingest_document()` (e.g. with `PermanentConfigurationError` and `Document`) actually correct?**
  _`ingest_document()` has 7 INFERRED edges - model-reasoned connections that need verification._
- **Should `Settings and embeddings` be split into smaller, more focused modules?**
  _Cohesion score 0.11932773109243698 - nodes in this community are weakly interconnected._