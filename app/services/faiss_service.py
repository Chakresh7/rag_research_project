from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import threading
from typing import Any, Iterator

import faiss
import numpy as np

from app.services.pinecone_service import VectorAdapter


_FILE_MAGIC = b"RAGFAISS1"
_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}


def _lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve())
    with _LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(key, threading.RLock())


@contextmanager
def _exclusive_file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as lock_file:
        if os.name == "nt":
            import msvcrt

            lock_file.seek(0, os.SEEK_END)
            if lock_file.tell() == 0:
                lock_file.write(b"\0")
                lock_file.flush()
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


class FaissVectorAdapter(VectorAdapter):
    """Persistent local cosine-similarity index using FAISS."""

    def __init__(self, index_path: str | Path, dimension: int = 384) -> None:
        if dimension <= 0:
            raise ValueError("FAISS vector dimension must be positive")
        self.path = Path(index_path)
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        self.dimension = dimension
        self._thread_lock = _lock_for(self.path)
        self._index = self._new_index()
        self._records: dict[str, dict[str, Any]] = {}
        with self._thread_lock, _exclusive_file_lock(self.lock_path):
            self._reload()

    def _new_index(self):
        return faiss.IndexIDMap2(faiss.IndexFlatIP(self.dimension))

    @staticmethod
    def _numeric_id(vector_id: str) -> int:
        return int.from_bytes(
            hashlib.sha256(vector_id.encode("utf-8")).digest()[:8], "big"
        ) & (2**63 - 1)

    def _reload(self) -> None:
        if not self.path.exists():
            self._index = self._new_index()
            self._records = {}
            return

        payload = self.path.read_bytes()
        header_size = len(_FILE_MAGIC) + 8
        if len(payload) < header_size or payload[:len(_FILE_MAGIC)] != _FILE_MAGIC:
            raise ValueError(f"Invalid FAISS index file: {self.path}")

        index_length = struct.unpack(">Q", payload[len(_FILE_MAGIC):header_size])[0]
        index_end = header_size + index_length
        if index_end > len(payload):
            raise ValueError(f"Truncated FAISS index file: {self.path}")

        index_bytes = np.frombuffer(payload[header_size:index_end], dtype=np.uint8)
        manifest = json.loads(payload[index_end:].decode("utf-8"))
        if manifest.get("dimension") != self.dimension:
            raise ValueError(
                f"FAISS index dimension is {manifest.get('dimension')}; configured dimension is {self.dimension}"
            )

        loaded_index = faiss.deserialize_index(index_bytes)
        records = manifest.get("records")
        if not isinstance(records, dict) or loaded_index.d != self.dimension or loaded_index.ntotal != len(records):
            raise ValueError(f"FAISS index data and metadata do not match: {self.path}")

        numeric_ids: set[int] = set()
        for vector_id, record in records.items():
            if not isinstance(record, dict) or not isinstance(record.get("metadata"), dict):
                raise ValueError(f"Invalid FAISS metadata record for vector {vector_id}")
            numeric_id = record.get("faiss_id")
            if numeric_id != self._numeric_id(vector_id) or numeric_id in numeric_ids:
                raise ValueError(f"Invalid or colliding FAISS vector ID for {vector_id}")
            numeric_ids.add(numeric_id)

        stored_ids = set(faiss.vector_to_array(loaded_index.id_map).tolist())
        if stored_ids != numeric_ids:
            raise ValueError(f"FAISS index IDs and metadata do not match: {self.path}")
        self._index = loaded_index
        self._records = records

    def _persist(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        index_bytes = faiss.serialize_index(self._index).tobytes()
        manifest = json.dumps(
            {"dimension": self.dimension, "records": self._records},
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        payload = _FILE_MAGIC + struct.pack(">Q", len(index_bytes)) + index_bytes + manifest

        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = temporary_file.name
                temporary_file.write(payload)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, self.path)
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)

    def upsert(self, vectors: list[dict[str, Any]]) -> None:
        if not vectors:
            return

        vector_ids: set[str] = set()
        normalized_vectors: list[np.ndarray] = []
        numeric_ids: list[int] = []
        records: dict[str, dict[str, Any]] = {}

        for vector in vectors:
            vector_id = vector.get("id")
            metadata = vector.get("metadata", {})
            if not isinstance(vector_id, str) or not vector_id:
                raise ValueError("Each FAISS vector must have a non-empty string ID")
            if vector_id in vector_ids:
                raise ValueError(f"Duplicate vector ID in upsert batch: {vector_id}")
            vector_ids.add(vector_id)
            if not isinstance(metadata, dict):
                raise ValueError(f"Metadata for vector {vector_id} must be an object")

            values = np.asarray(vector.get("values"), dtype=np.float32)
            if values.ndim != 1 or values.size != self.dimension:
                raise ValueError(f"Vector {vector_id} must contain exactly {self.dimension} values")
            if not np.isfinite(values).all():
                raise ValueError(f"Vector {vector_id} contains non-finite values")
            norm = float(np.linalg.norm(values))
            if norm == 0:
                raise ValueError(f"Vector {vector_id} must not be a zero vector")
            try:
                json.dumps(metadata, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Metadata for vector {vector_id} must be JSON serializable") from exc

            numeric_id = self._numeric_id(vector_id)
            normalized_vectors.append(values / norm)
            numeric_ids.append(numeric_id)
            records[vector_id] = {"faiss_id": numeric_id, "metadata": metadata}

        if len(set(numeric_ids)) != len(numeric_ids):
            raise ValueError("FAISS numeric vector ID collision in upsert batch")

        with self._thread_lock, _exclusive_file_lock(self.lock_path):
            self._reload()
            existing_numeric_ids = {
                self._records[vector_id]["faiss_id"]
                for vector_id in vector_ids
                if vector_id in self._records
            }
            for vector_id, record in records.items():
                numeric_id = record["faiss_id"]
                for stored_id, stored_record in self._records.items():
                    if stored_record["faiss_id"] == numeric_id and stored_id != vector_id:
                        raise ValueError(f"FAISS numeric vector ID collision for {vector_id}")

            if existing_numeric_ids:
                self._index.remove_ids(np.asarray(sorted(existing_numeric_ids), dtype=np.int64))
            self._index.add_with_ids(
                np.vstack(normalized_vectors).astype(np.float32, copy=False),
                np.asarray(numeric_ids, dtype=np.int64),
            )
            self._records.update(records)
            self._persist()

    def delete_by_document(self, document_id: str) -> None:
        with self._thread_lock, _exclusive_file_lock(self.lock_path):
            self._reload()
            removed_ids = [
                record["faiss_id"]
                for record in self._records.values()
                if record["metadata"].get("document_id") == document_id
            ]
            if not removed_ids:
                return

            self._index.remove_ids(np.asarray(removed_ids, dtype=np.int64))
            self._records = {
                vector_id: record
                for vector_id, record in self._records.items()
                if record["metadata"].get("document_id") != document_id
            }
            self._persist()

    def search(
        self,
        query_vector: list[float],
        top_k: int = 5,
        document_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if top_k <= 0:
            raise ValueError("top_k must be positive")
        query = np.asarray(query_vector, dtype=np.float32)
        if query.ndim != 1 or query.size != self.dimension:
            raise ValueError(f"Query vector must contain exactly {self.dimension} values")
        if not np.isfinite(query).all():
            raise ValueError("Query vector contains non-finite values")
        norm = float(np.linalg.norm(query))
        if norm == 0:
            raise ValueError("Query vector must not be a zero vector")

        with self._thread_lock, _exclusive_file_lock(self.lock_path):
            self._reload()
            if self._index.ntotal == 0:
                return []

            query = (query / norm).reshape(1, -1)
            scores, numeric_ids = self._index.search(query, int(self._index.ntotal))
            matches = []
            records_by_numeric_id = {
                record["faiss_id"]: (vector_id, record)
                for vector_id, record in self._records.items()
            }
            for score, numeric_id in zip(scores[0], numeric_ids[0]):
                if numeric_id < 0:
                    continue
                entry = records_by_numeric_id.get(int(numeric_id))
                if entry is None:
                    raise ValueError(f"FAISS vector ID {numeric_id} has no metadata record")
                vector_id, record = entry
                metadata = record["metadata"]
                if document_id is not None and metadata.get("document_id") != document_id:
                    continue
                matches.append({"id": vector_id, "score": float(score), "metadata": metadata})
                if len(matches) == top_k:
                    break
            return matches

    @property
    def count(self) -> int:
        with self._thread_lock, _exclusive_file_lock(self.lock_path):
            self._reload()
            return int(self._index.ntotal)
