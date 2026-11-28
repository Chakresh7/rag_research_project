from abc import ABC, abstractmethod
import hashlib
import numpy as np

from app.core.errors import PermanentConfigurationError


class EmbeddingAdapter(ABC):
    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...


class DeterministicEmbeddingAdapter(EmbeddingAdapter):
    """Offline deterministic fallback for tests and local development."""

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            seed = int.from_bytes(digest[:8], "big")
            rng = np.random.default_rng(seed)
            vector = rng.normal(size=self.dimension).astype(np.float32)
            norm = np.linalg.norm(vector)
            vectors.append((vector / norm).tolist())
        return vectors


class SentenceTransformerEmbeddingAdapter(EmbeddingAdapter):
    def __init__(self, model_name: str, dimension: int = 384) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise PermanentConfigurationError(
                "Install the embeddings extra to use the configured embedding model"
            ) from exc
        self.model = SentenceTransformer(model_name)
        self.dimension = dimension

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self.model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        if len(vectors) and len(vectors[0]) != self.dimension:
            raise ValueError(f"Embedding dimension mismatch: expected {self.dimension}, got {len(vectors[0])}")
        return vectors.tolist()
