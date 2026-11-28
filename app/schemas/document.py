from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class UploadDocumentResult(BaseModel):
    document_id: UUID
    filename: str
    status: str
    job_id: UUID


class RejectedFile(BaseModel):
    filename: str
    reason_code: str
    message: str


class UploadResponse(BaseModel):
    message: str
    documents: list[UploadDocumentResult]
    rejected_files: list[RejectedFile]


class DocumentDetail(BaseModel):
    document_id: UUID
    filename: str
    file_size: int
    status: str
    page_count: int | None
    chunk_count: int | None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    documents: list[DocumentDetail]
    next_cursor: str | None = None
