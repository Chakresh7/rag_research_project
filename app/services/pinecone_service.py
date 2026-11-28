from abc import ABC, abstractmethod
from typing import Any


def deterministic_vector_id(document_id: str, page_number: int, chunk_index: int) -> str:
    return f"{document_id}_{page_number}_{chunk_index}"


class VectorAdapter(ABC):
    @abstractmethod
    def upsert(self, vectors: list[dict[str, Any]]) -> None: ...

    @abstractmethod
    def delete_by_document(self, document_id: str) -> None: ...


class PineconeAdapter(VectorAdapter):
    def __init__(self, api_key: str, index_name: str, namespace: str = "") -> None:
        if not api_key:
            raise ValueError("PINECONE_API_KEY is required")
        from pinecone import Pinecone

        self.index = Pinecone(api_key=api_key).Index(index_name)
        self.namespace = namespace

    def upsert(self, vectors: list[dict[str, Any]]) -> None:
        self.index.upsert(vectors=vectors, namespace=self.namespace)

    def delete_by_document(self, document_id: str) -> None:
        self.index.delete(filter={"document_id": {"$eq": document_id}}, namespace=self.namespace)


class InMemoryVectorAdapter(VectorAdapter):
    def __init__(self) -> None:
        self.vectors: dict[str, dict[str, Any]] = {}

    def upsert(self, vectors: list[dict[str, Any]]) -> None:
        for vector in vectors:
            self.vectors[vector["id"]] = vector

    def delete_by_document(self, document_id: str) -> None:
        self.vectors = {
            vector_id: vector
            for vector_id, vector in self.vectors.items()
            if vector.get("metadata", {}).get("document_id") != document_id
        }
