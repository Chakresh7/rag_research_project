import json
import base64
import sys
from types import SimpleNamespace

import pymupdf
from langchain_core.documents import Document

from app.ingestion.chunker import chunk_documents
from app.ingestion.pdf_loader import PDFImage, PDFPage, load_pdf_pages
from app.ingestion.pipeline import build_page_documents
from app.ingestion.text_cleaner import clean_text
from app.ingestion.vision_service import OpenAIVisionAdapter
from app.services.pinecone_service import deterministic_vector_id
from app.services.storage_service import LocalStorageAdapter


def test_clean_text_normalizes_whitespace():
    assert clean_text("A\r\n\r\n  research   paper") == "A\n\nresearch paper"


def test_chunk_preserves_metadata():
    document = Document(page_content="One two three", metadata={"page_number": 2})
    chunks = chunk_documents([document], "paper.pdf", "doc-1", chunk_size=100, chunk_overlap=10)
    assert chunks
    assert chunks[0]["metadata"]["document_id"] == "doc-1"
    assert chunks[0]["metadata"]["filename"] == "paper.pdf"
    assert chunks[0]["metadata"]["page_number"] == 2


def test_page_artifacts_are_stored_and_referenced_in_chunks():
    class MemoryStorage:
        def __init__(self):
            self.objects = {}

        def upload(self, key, data, content_type="application/pdf"):
            self.objects[key] = (data, content_type)

    class FakeVision:
        def describe_image(self, image, content_type):
            assert image == b"figure-bytes"
            assert content_type == "image/jpeg"
            return "The chart shows accuracy increasing with training steps."

    storage = MemoryStorage()
    documents = build_page_documents(
        [
            PDFPage(
                page_number=3,
                text="Results are summarized below.",
                tables=[{"rows": [["Method", "Score"], ["A", "0.91"]]}],
                images=[PDFImage(b"figure-bytes", "jpg")],
            )
        ],
        storage,
        "documents/user/doc/assets",
        FakeVision(),
    )

    table_key = "documents/user/doc/assets/page-3/table-1.json"
    image_key = "documents/user/doc/assets/page-3/image-1.jpg"
    assert json.loads(storage.objects[table_key][0]) == {
        "page_number": 3,
        "table_index": 1,
        "rows": [["Method", "Score"], ["A", "0.91"]],
    }
    assert storage.objects[table_key][1] == "application/json"
    assert storage.objects[image_key] == (b"figure-bytes", "image/jpeg")
    assert "structured JSON" in documents[0].page_content
    assert "accuracy increasing" in documents[0].page_content

    chunks = chunk_documents(documents, "paper.pdf", "doc-1", chunk_size=100, chunk_overlap=10)
    assert chunks[0]["metadata"]["page_number"] == 3
    assert chunks[0]["metadata"]["table_asset_keys"] == [table_key]
    assert chunks[0]["metadata"]["image_asset_keys"] == [image_key]
    assert chunks[0]["metadata"]["image_summaries"] == [
        "The chart shows accuracy increasing with training steps."
    ]


def test_load_pdf_pages_extracts_tables_and_image_blocks(monkeypatch):
    from app.ingestion import pdf_loader

    class FakePDF:
        def __enter__(self):
            return [FakePage()]

        def __exit__(self, *_):
            return None

    class FakePage:
        def get_text(self, mode):
            if mode == "text":
                return "Page text"
            return {
                "blocks": [
                    {"type": 0, "text": "Page text"},
                    {"type": 1, "image": b"image-bytes", "ext": "png"},
                ]
            }

        def find_tables(self):
            return SimpleNamespace(
                tables=[SimpleNamespace(extract=lambda: [["Header"], ["Value"]])]
            )

    monkeypatch.setattr(pdf_loader.pymupdf, "open", lambda _: FakePDF())

    pages = pdf_loader.load_pdf_pages("paper.pdf")

    assert pages == [
        PDFPage(
            page_number=1,
            text="Page text",
            tables=[{"rows": [["Header"], ["Value"]]}],
            images=[PDFImage(b"image-bytes", "png")],
        )
    ]


def test_load_pdf_pages_renders_vector_figures_with_their_caption(tmp_path):
    source = pymupdf.open()
    page = source.new_page(width=400, height=500)
    page.draw_rect(
        pymupdf.Rect(100, 100, 300, 250),
        color=(0, 0, 0),
        fill=(0.2, 0.6, 0.9),
    )
    page.insert_text((100, 280), "Figure 1: A vector chart.", fontsize=12)
    pdf_path = tmp_path / "vector-figure.pdf"
    source.save(pdf_path)
    source.close()

    [loaded_page] = load_pdf_pages(str(pdf_path))

    assert len(loaded_page.images) == 1
    figure = loaded_page.images[0]
    assert figure.figure_number == 1
    assert figure.extension == "png"
    rendered = pymupdf.open(stream=figure.data, filetype="png")
    assert 250 < rendered[0].rect.width < 400
    assert 200 < rendered[0].rect.height < 500


def test_figure_assets_keep_the_pdf_figure_number():
    class MemoryStorage:
        def __init__(self):
            self.objects = {}

        def upload(self, key, data, content_type="application/pdf"):
            self.objects[key] = (data, content_type)

    class FakeVision:
        def describe_image(self, image, content_type):
            assert image == b"rendered-figure"
            assert content_type == "image/png"
            return "A vector chart."

    storage = MemoryStorage()
    documents = build_page_documents(
        [
            PDFPage(
                page_number=2,
                text="Results.",
                tables=[],
                images=[PDFImage(b"rendered-figure", "png", figure_number=3)],
            )
        ],
        storage,
        "documents/user/doc/assets",
        FakeVision(),
    )

    figure_key = "documents/user/doc/assets/page-2/figure-3.png"
    assert storage.objects[figure_key] == (b"rendered-figure", "image/png")
    assert documents[0].metadata["image_asset_keys"] == [figure_key]


def test_local_storage_deletes_only_the_requested_prefix(tmp_path):
    storage = LocalStorageAdapter(str(tmp_path))
    storage.upload("documents/user/doc/original.pdf", b"pdf")
    storage.upload("documents/user/doc/assets/image.png", b"image")
    storage.upload("documents/user/other/original.pdf", b"other")

    storage.delete_prefix("documents/user/doc/")

    assert not (tmp_path / "documents" / "user" / "doc").exists()
    assert (tmp_path / "documents" / "user" / "other" / "original.pdf").read_bytes() == b"other"


def test_openai_vision_adapter_sends_image_and_returns_description(monkeypatch):
    request = {}

    class FakeOpenAI:
        def __init__(self, api_key):
            assert api_key == "test-key"
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self.create_completion)
            )

        def create_completion(self, **kwargs):
            request.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="A labeled research chart.")
                    )
                ]
            )

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    adapter = OpenAIVisionAdapter("test-key", "test-vision-model")

    assert adapter.describe_image(b"image-bytes", "image/png") == "A labeled research chart."
    image_url = request["messages"][0]["content"][1]["image_url"]["url"]
    assert image_url == f"data:image/png;base64,{base64.b64encode(b'image-bytes').decode()}"
    assert request["model"] == "test-vision-model"
    assert request["max_completion_tokens"] == 400


def test_deterministic_vector_id():
    assert deterministic_vector_id("doc-1", 3, 7) == "doc-1_3_7"
