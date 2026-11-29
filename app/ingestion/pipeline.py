import json
import mimetypes
from pathlib import Path
import tempfile

from langchain_core.documents import Document as LangChainDocument

from app.core.config import get_settings
from app.ingestion.chunker import chunk_documents
from app.ingestion.pdf_loader import PDFPage, load_pdf_pages
from app.ingestion.text_cleaner import clean_text
from app.ingestion.vision_service import VisionAdapter, get_vision_adapter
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
            asset_prefix = f"{document.storage_key.rsplit('/', 1)[0]}/assets"
            extracted_pages = build_page_documents(
                pages,
                storage,
                asset_prefix,
            )
            cleaned_pages = []
            empty_pages = 0
            for page in extracted_pages:
                cleaned = clean_text(page.page_content)
                if not cleaned:
                    empty_pages += 1
                else:
                    page.page_content = cleaned
                    cleaned_pages.append(page)
            if not cleaned_pages:
                raise UnsupportedPDFError(
                    "No extractable text, tables, or images were found; scanned PDFs and OCR are unsupported"
                )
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


def build_page_documents(
    pages: list[PDFPage],
    storage,
    asset_prefix: str,
    vision_adapter: VisionAdapter | None = None,
) -> list[LangChainDocument]:
    documents: list[LangChainDocument] = []
    for page in pages:
        sections = [page.text] if page.text.strip() else []
        table_asset_keys: list[str] = []
        image_asset_keys: list[str] = []
        image_summaries: list[str] = []

        for table_index, table in enumerate(page.tables, start=1):
            table_key = (
                f"{asset_prefix}/page-{page.page_number}/table-{table_index}.json"
            )
            table_json = json.dumps(
                {
                    "page_number": page.page_number,
                    "table_index": table_index,
                    **table,
                },
                ensure_ascii=False,
            )
            storage.upload(
                table_key,
                table_json.encode("utf-8"),
                content_type="application/json",
            )
            table_asset_keys.append(table_key)
            sections.append(f"Table {table_index} (structured JSON):\n{table_json}")

        image_index = 0
        for image in page.images:
            extension = "".join(
                character for character in image.extension if character.isalnum()
            )[:8].lower() or "bin"
            content_type = mimetypes.guess_type(f"image.{extension}")[0]
            if not content_type or not content_type.startswith("image/"):
                content_type = f"image/{extension}"
            if image.figure_number is not None:
                asset_name = f"figure-{image.figure_number}.{extension}"
            else:
                image_index += 1
                asset_name = f"image-{image_index}.{extension}"
            image_key = f"{asset_prefix}/page-{page.page_number}/{asset_name}"
            storage.upload(image_key, image.data, content_type=content_type)
            if vision_adapter is None:
                vision_adapter = get_vision_adapter()
            summary = vision_adapter.describe_image(image.data, content_type)
            image_asset_keys.append(image_key)
            image_summaries.append(summary)
            sections.append(f"Figure {image_index} description: {summary}")

        metadata: dict[str, int | list[str]] = {"page_number": page.page_number}
        if table_asset_keys:
            metadata["table_asset_keys"] = table_asset_keys
        if image_asset_keys:
            metadata["image_asset_keys"] = image_asset_keys
            metadata["image_summaries"] = image_summaries
        documents.append(
            LangChainDocument(page_content="\n\n".join(sections), metadata=metadata)
        )
    return documents


def sanitize_filename(filename: str) -> str:
    return Path(filename).name or "document.pdf"
