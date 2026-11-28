from langchain_core.documents import Document

from app.ingestion.chunker import chunk_documents
from app.ingestion.text_cleaner import clean_text
from app.services.pinecone_service import deterministic_vector_id


def test_clean_text_normalizes_whitespace():
    assert clean_text("A\r\n\r\n  research   paper") == "A\n\nresearch paper"


def test_chunk_preserves_metadata():
    document = Document(page_content="One two three", metadata={"page_number": 2})
    chunks = chunk_documents([document], "paper.pdf", "doc-1", chunk_size=100, chunk_overlap=10)
    assert chunks
    assert chunks[0]["metadata"]["document_id"] == "doc-1"
    assert chunks[0]["metadata"]["filename"] == "paper.pdf"
    assert chunks[0]["metadata"]["page_number"] == 2


def test_deterministic_vector_id():
    assert deterministic_vector_id("doc-1", 3, 7) == "doc-1_3_7"
