from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    database_url: str = "sqlite:///./research_rag.db"
    redis_url: str = "redis://localhost:6379/0"

    aws_region: str = "us-east-1"
    s3_bucket_name: str = "research-rag-local"
    aws_access_key_id: str | None = None
    aws_secret_access_key: str | None = None
    aws_endpoint_url: str | None = None

    openai_api_key: str | None = None
    openai_vision_model: str = "gpt-4o-mini"

    pinecone_api_key: str | None = None
    pinecone_index_name: str = "research-paper-index"
    vector_store: Literal["faiss", "pinecone"] | None = None
    faiss_index_path: str = "storage/faiss/research-paper.index"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384

    max_upload_files: int = Field(default=10, gt=0)
    max_file_size_mb: int = Field(default=25, gt=0)
    chunk_size: int = Field(default=1000, gt=0)
    chunk_overlap: int = Field(default=150, ge=0)
    embedding_batch_size: int = Field(default=32, gt=0)
    pinecone_batch_size: int = Field(default=100, gt=0)
    worker_max_retries: int = Field(default=5, ge=0)

    @model_validator(mode="after")
    def validate_chunk_settings(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
