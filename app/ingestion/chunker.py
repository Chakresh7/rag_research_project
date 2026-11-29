from typing import Any

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


def chunk_documents(
    documents: list[Document],
    filename: str,
    document_id: str,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
) -> list[dict[str, Any]]:
    splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        encoding_name="cl100k_base",
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    chunks: list[dict[str, Any]] = []
    for document in documents:
        page_number = int(document.metadata.get("page_number", 1))
        for piece in splitter.split_text(document.page_content):
            metadata = {
                "document_id": document_id,
                "filename": filename,
                "page_number": page_number,
                "chunk_index": len(chunks),
                "category": "research_paper",
            }
            for key in ("table_asset_keys", "image_asset_keys", "image_summaries"):
                if key in document.metadata:
                    metadata[key] = document.metadata[key]
            chunks.append(
                {
                    "text": piece,
                    "metadata": metadata,
                }
            )
    return chunks
