import hashlib
import json
import logging
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, status
from sqlmodel import Session, select

from app.core.config import get_settings
from app.db.database import get_session
from app.db.models import Document, DocumentStatus, IngestionJob, OutboxEvent
from app.schemas.document import (
    DocumentDetail,
    DocumentListResponse,
    RejectedFile,
    UploadDocumentResult,
    UploadResponse,
)
from app.services.storage_service import get_storage
from app.utils.file_validator import sanitize_filename, validate_pdf_bytes

router = APIRouter()
logger = logging.getLogger(__name__)


def get_user_id(x_user_id: str | None = Header(default=None)) -> UUID:
    if not x_user_id:
        raise HTTPException(status_code=401, detail="X-User-ID is required")
    try:
        return UUID(x_user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid X-User-ID")


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_documents(
    files: list[UploadFile] = File(...),
    user_id: UUID = Depends(get_user_id),
    session: Session = Depends(get_session),
) -> UploadResponse:
    settings = get_settings()
    accepted: list[UploadDocumentResult] = []
    rejected: list[RejectedFile] = []

    if len(files) > settings.max_upload_files:
        raise HTTPException(status_code=400, detail=f"Maximum {settings.max_upload_files} files are allowed")

    storage = get_storage()
    for upload in files:
        filename = upload.filename or ""
        if upload.content_type not in (None, "application/pdf", "application/x-pdf"):
            rejected.append(
                RejectedFile(
                    filename=filename,
                    reason_code="INVALID_MIME_TYPE",
                    message="The file MIME type is not PDF",
                )
            )
            continue

        max_size_bytes = settings.max_file_size_mb * 1024 * 1024
        data = await upload.read(max_size_bytes + 1)
        valid, reason_code, message = validate_pdf_bytes(data, filename, max_size_bytes)
        if not valid:
            rejected.append(
                RejectedFile(
                    filename=filename,
                    reason_code=reason_code or "INVALID_PDF",
                    message=message or "Invalid PDF",
                )
            )
            continue

        document_id = uuid4()
        clean_name = sanitize_filename(upload.filename or "document.pdf")
        key = f"documents/{user_id}/{document_id}/{clean_name}"
        digest = hashlib.sha256(data).hexdigest()
        try:
            storage.upload(key, data)
            document = Document(
                id=document_id,
                user_id=user_id,
                filename=clean_name,
                storage_bucket=settings.s3_bucket_name,
                storage_key=key,
                file_size=len(data),
                file_hash=digest,
                status=DocumentStatus.queued.value,
            )
            job = IngestionJob(document_id=document_id, status="queued")
            session.add(document)
            session.add(job)
            session.flush()
            event = OutboxEvent(
                event_type="ingestion.dispatch",
                payload=json.dumps({"job_id": str(job.id), "document_id": str(document_id)}),
            )
            session.add(event)
            session.commit()
            accepted.append(
                UploadDocumentResult(
                    document_id=document_id,
                    filename=clean_name,
                    status="queued",
                    job_id=job.id,
                )
            )
        except Exception:
            session.rollback()
            logger.exception("Failed to persist uploaded PDF", extra={"document_id": str(document_id)})
            try:
                storage.delete(key)
            except Exception:
                logger.exception(
                    "Failed to clean up uploaded PDF after persistence error",
                    extra={"document_id": str(document_id)},
                )
            rejected.append(RejectedFile(filename=clean_name, reason_code="UPLOAD_FAILED", message="The file could not be accepted"))

    return UploadResponse(
        message="Upload processing accepted" if accepted else "No files accepted",
        documents=accepted,
        rejected_files=rejected,
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user_id: UUID = Depends(get_user_id),
    session: Session = Depends(get_session),
) -> DocumentListResponse:
    statement = select(Document).where(Document.user_id == user_id)
    if status_filter:
        statement = statement.where(Document.status == status_filter)
    statement = statement.order_by(Document.created_at.desc(), Document.id).offset(offset).limit(limit)
    documents = session.exec(statement).all()
    return DocumentListResponse(
        documents=[
            DocumentDetail(
                document_id=item.id,
                filename=item.filename,
                file_size=item.file_size,
                status=item.status,
                page_count=item.total_pages,
                chunk_count=item.total_chunks,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
            for item in documents
        ],
        next_cursor=str(offset + limit) if len(documents) == limit else None,
    )


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(
    document_id: UUID,
    user_id: UUID = Depends(get_user_id),
    session: Session = Depends(get_session),
) -> DocumentDetail:
    document = session.exec(select(Document).where(Document.id == document_id, Document.user_id == user_id)).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    return DocumentDetail(
        document_id=document.id,
        filename=document.filename,
        file_size=document.file_size,
        status=document.status,
        page_count=document.total_pages,
        chunk_count=document.total_chunks,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


@router.delete("/{document_id}")
def delete_document(
    document_id: UUID,
    user_id: UUID = Depends(get_user_id),
    session: Session = Depends(get_session),
) -> dict[str, str]:
    document = session.exec(select(Document).where(Document.id == document_id, Document.user_id == user_id)).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    if document.status == DocumentStatus.deleted.value:
        return {"message": "Document already deleted", "status": "deleted"}
    if document.status == DocumentStatus.deleting.value:
        return {"message": "Document cleanup already in progress", "status": "deleting"}
    document.status = DocumentStatus.deleting.value
    document.updated_at = datetime.now(timezone.utc)
    session.add(document)
    session.flush()
    event = OutboxEvent(
        event_type="document.delete",
        payload=json.dumps({"document_id": str(document_id), "user_id": str(user_id)}),
    )
    session.add(event)
    session.commit()
    return {"message": "Document cleanup accepted", "status": "deleting"}
