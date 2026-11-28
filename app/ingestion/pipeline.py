from pathlib import Path
import tempfile

from app.core.config import get_settings
from app.ingestion.chunker import chunk_documents
from app.ingestion.pdf_loader import load_pdf_pages
from app.ingestion.text_cleaner import clean_text
from app.services.pinecone_service import deterministic_vector_id


class UnsupportedPDFError(Exception):
    pass


class TransientIngestionError(Exception):
    pass


def run_ingestion(document, storage, embedding_adapter, vector_adapter, status_update) -> dict:
    settings = get_settings()
    temp_path: Path | None = None
    try:
        status_update("downloading")
        data = storage.download(document.storage_key)
        with tempfile.TemporaryDirectory(prefix="research-rag-") as directory:
            temp_path = Path(directory) / sanitize_filename(document.filename)
            temp_path.write_bytes(data)
            status_update("extracting")
            pages = load_pdf_pages(str(temp_path))
            cleaned_pages = []
            empty_pages = 0
            for page in pages:
                cleaned = clean_text(page.page_content)
                if not cleaned:
                    empty_pages += 1
                else:
                    page.page_content = cleaned
                    cleaned_pages.append(page)
            if not cleaned_pages:
                raise UnsupportedPDFError("No extractable text was found; scanned PDFs and OCR are unsupported")
            if empty_pages:
                import logging
                logging.getLogger(__name__).info(
                    "PDF extraction skipped empty pages",
                    extra={"document_id": str(document.id), "empty_pages": empty_pages},
                )

            status_update("chunking")
            chunks = chunk_documents(
                cleaned_pages,
                document.filename,
                str(document.id),
                settings.chunk_size,
                settings.chunk_overlap,
            )
            if not chunks:
                raise UnsupportedPDFError("No usable chunks could be created")

            status_update("embedding", total_chunks=len(chunks))
            vectors: list[dict] = []
            batch_size = settings.embedding_batch_size
            for start in range(0, len(chunks), batch_size):
                batch = chunks[start:start + batch_size]
                embeddings = embedding_adapter.embed_documents([item["text"] for item in batch])
                for item, embedding in zip(batch, embeddings):
                    metadata = dict(item["metadata"])
                    metadata["text"] = item["text"]
                    metadata["category"] = "research_paper"
                    page_number = metadata["page_number"]
                    chunk_index = metadata["chunk_index"]
                    vectors.append({
                        "id": deterministic_vector_id(str(document.id), page_number, chunk_index),
                        "values": embedding,
                        "metadata": metadata,
                    })

            status_update("indexing", total_chunks=len(chunks), processed_chunks=0)
            for start in range(0, len(vectors), settings.pinecone_batch_size):
                batch = vectors[start:start + settings.pinecone_batch_size]
                vector_adapter.upsert(batch)
                status_update(
                    "indexing",
                    total_chunks=len(chunks),
                    processed_chunks=min(start + len(batch), len(chunks)),
                )
            status_update("completed", total_chunks=len(chunks), processed_chunks=len(chunks))
            return {"total_pages": len(pages), "total_chunks": len(chunks)}
    finally:
        temp_path = None


def sanitize_filename(filename: str) -> str:
    return Path(filename).name or "document.pdf"
