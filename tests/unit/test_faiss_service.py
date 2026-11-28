import numpy as np
import pytest

from app.services.faiss_service import FaissVectorAdapter


def vector(vector_id: str, values: list[float], document_id: str) -> dict:
    return {
        "id": vector_id,
        "values": values,
        "metadata": {"document_id": document_id, "text": vector_id},
    }


def test_faiss_persists_vectors_and_is_idempotent(tmp_path):
    index_path = tmp_path / "research.index"
    first = FaissVectorAdapter(index_path, dimension=3)
    item = vector("doc-a_1_0", [1.0, 0.0, 0.0], "doc-a")

    first.upsert([item])
    first.upsert([vector("doc-a_1_0", [0.0, 1.0, 0.0], "doc-a")])

    reloaded = FaissVectorAdapter(index_path, dimension=3)
    assert reloaded.count == 1
    result = reloaded.search([0.0, 1.0, 0.0], top_k=1)
    assert result[0]["id"] == "doc-a_1_0"
    assert result[0]["metadata"]["text"] == "doc-a_1_0"
    assert result[0]["score"] == pytest.approx(1.0)


def test_faiss_delete_by_document_keeps_other_documents(tmp_path):
    adapter = FaissVectorAdapter(tmp_path / "research.index", dimension=3)
    adapter.upsert(
        [
            vector("doc-a_1_0", [1.0, 0.0, 0.0], "doc-a"),
            vector("doc-b_1_0", [0.0, 1.0, 0.0], "doc-b"),
        ]
    )

    adapter.delete_by_document("doc-a")

    assert adapter.count == 1
    assert adapter.search([1.0, 0.0, 0.0], document_id="doc-a") == []
    assert adapter.search([0.0, 1.0, 0.0], document_id="doc-b")[0]["id"] == "doc-b_1_0"


def test_faiss_rejects_vectors_with_wrong_dimension(tmp_path):
    adapter = FaissVectorAdapter(tmp_path / "research.index", dimension=3)

    with pytest.raises(ValueError, match="exactly 3 values"):
        adapter.upsert([vector("doc-a_1_0", [1.0, 0.0], "doc-a")])


def test_faiss_normalizes_vectors_for_cosine_search(tmp_path):
    adapter = FaissVectorAdapter(tmp_path / "research.index", dimension=3)
    adapter.upsert(
        [
            vector("parallel", [10.0, 0.0, 0.0], "doc-a"),
            vector("orthogonal", [0.0, 3.0, 0.0], "doc-a"),
        ]
    )

    results = adapter.search([2.0, 0.0, 0.0], top_k=2)

    assert [item["id"] for item in results] == ["parallel", "orthogonal"]
    assert results[0]["score"] == pytest.approx(1.0)
    assert results[1]["score"] == pytest.approx(0.0)
