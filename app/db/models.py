from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Index, Text
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentStatus(str, Enum):
    uploaded = "uploaded"
    queued = "queued"
    processing = "processing"
    completed = "completed"
    failed = "failed"
    deleting = "deleting"
    deleted = "deleted"


class JobStatus(str, Enum):
    queued = "queued"
    processing = "processing"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class Document(SQLModel, table=True):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_user_created", "user_id", "created_at"),
        Index("ix_documents_user_status", "user_id", "status"),
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID
    filename: str = Field(max_length=255)
    storage_bucket: str = Field(max_length=255)
    storage_key: str = Field(sa_type=Text, unique=True)
    file_size: int
    file_hash: str = Field(max_length=64)
    status: str = Field(default=DocumentStatus.queued.value)
    total_pages: Optional[int] = None
    total_chunks: Optional[int] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    pinecone_deleted: bool = False
    s3_deleted: bool = False


class IngestionJob(SQLModel, table=True):
    __tablename__ = "ingestion_jobs"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    document_id: UUID = Field(foreign_key="documents.id", index=True)
    status: str = Field(default=JobStatus.queued.value)
    stage: Optional[str] = None
    retry_count: int = 0
    total_chunks: Optional[int] = None
    processed_chunks: int = 0
    error_code: Optional[str] = Field(default=None, max_length=64)
    error_message: Optional[str] = Field(default=None, sa_type=Text)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class OutboxEvent(SQLModel, table=True):
    __tablename__ = "outbox_events"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    event_type: str = Field(max_length=64)
    payload: str = Field(sa_type=Text)
    dispatched: bool = False
    attempts: int = 0
    last_error: Optional[str] = Field(default=None, sa_type=Text)
    created_at: datetime = Field(default_factory=utcnow)
    dispatched_at: Optional[datetime] = None
