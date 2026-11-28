import json
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlmodel import Session, select

from app.db.database import get_session
from app.db.models import Document, IngestionJob, JobStatus, OutboxEvent
from app.schemas.job import JobProgress, JobStatusResponse, RetryResponse

router = APIRouter()


def get_user_id(x_user_id: str | None = Header(default=None)) -> UUID:
    if not x_user_id:
        raise HTTPException(status_code=401, detail="X-User-ID is required")
    try:
        return UUID(x_user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid X-User-ID")


@router.get("/{job_id}", response_model=JobStatusResponse)
def get_job(
    job_id: UUID,
    user_id: UUID = Depends(get_user_id),
    session: Session = Depends(get_session),
) -> JobStatusResponse:
    job = session.get(IngestionJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    document = session.get(Document, job.document_id)
    if not document or document.user_id != user_id:
        raise HTTPException(status_code=404, detail="Job not found")
    error = None
    if job.error_code or job.error_message:
        error = {"code": job.error_code or "INGESTION_FAILED", "message": job.error_message or "Ingestion failed"}
    return JobStatusResponse(
        job_id=job.id,
        document_id=job.document_id,
        status=job.status,
        stage=job.stage,
        progress=JobProgress(total_chunks=job.total_chunks, processed_chunks=job.processed_chunks),
        retry_count=job.retry_count,
        error=error,
    )


@router.post("/{job_id}/retry", response_model=RetryResponse)
def retry_job(
    job_id: UUID,
    user_id: UUID = Depends(get_user_id),
    session: Session = Depends(get_session),
) -> RetryResponse:
    job = session.get(IngestionJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    document = session.get(Document, job.document_id)
    if not document or document.user_id != user_id:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != JobStatus.failed.value or document.status != "failed":
        raise HTTPException(status_code=409, detail="Only failed jobs can be retried")

    job.status = JobStatus.queued.value
    job.stage = None
    job.retry_count += 1
    job.error_code = None
    job.error_message = None
    job.processed_chunks = 0
    job.completed_at = None
    document.status = "queued"
    session.add(job)
    session.add(document)
    session.flush()
    event = OutboxEvent(
        event_type="ingestion.dispatch",
        payload=json.dumps({"job_id": str(job.id), "document_id": str(job.document_id)}),
    )
    session.add(event)
    session.commit()
    return RetryResponse(job_id=job.id, document_id=job.document_id, status="queued")
