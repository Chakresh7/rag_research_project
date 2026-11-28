from uuid import UUID

from pydantic import BaseModel


class JobProgress(BaseModel):
    total_chunks: int | None = None
    processed_chunks: int = 0


class JobStatusResponse(BaseModel):
    job_id: UUID
    document_id: UUID
    status: str
    stage: str | None = None
    progress: JobProgress
    retry_count: int
    error: dict[str, str] | None = None


class RetryResponse(BaseModel):
    job_id: UUID
    document_id: UUID
    status: str
