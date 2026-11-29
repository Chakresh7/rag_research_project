from datetime import datetime, timezone
import logging
import random
from typing import Any
from uuid import UUID

from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.errors import PermanentConfigurationError
from app.db.database import engine
from app.db.models import Document, DocumentStatus, IngestionJob, JobStatus
from app.ingestion.embedding_service import DeterministicEmbeddingAdapter, SentenceTransformerEmbeddingAdapter
from app.ingestion.pipeline import UnsupportedPDFError, run_ingestion
from app.services.faiss_service import FaissVectorAdapter
from app.services.pinecone_service import PineconeAdapter
from app.services.storage_service import get_storage
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_embedding_adapter():
    settings = get_settings()
    if settings.app_env != "local":
        return SentenceTransformerEmbeddingAdapter(settings.embedding_model, settings.embedding_dimension)
    return DeterministicEmbeddingAdapter(settings.embedding_dimension)


def get_vector_adapter():
    settings = get_settings()
    vector_store = settings.vector_store or ("faiss" if settings.app_env == "local" else "pinecone")
    if vector_store == "faiss":
        return FaissVectorAdapter(settings.faiss_index_path, settings.embedding_dimension)
    if not settings.pinecone_api_key:
        raise PermanentConfigurationError("PINECONE_API_KEY is required when VECTOR_STORE=pinecone")
    return PineconeAdapter(settings.pinecone_api_key, settings.pinecone_index_name, namespace=str(settings.app_env))


@celery_app.task(name="app.workers.tasks.ingest_document", bind=True)
def ingest_document(self, job_id: str, document_id: str) -> dict[str, Any]:
    settings = get_settings()
    with Session(engine) as session:
        job = session.exec(
            select(IngestionJob)
            .where(IngestionJob.id == UUID(job_id))
            .with_for_update()
        ).first()
        document = session.get(Document, UUID(document_id))
        if not job or not document:
            return {"status": "ignored", "reason": "Job or document not found"}
        if job.status != JobStatus.queued.value or document.status != DocumentStatus.queued.value:
            return {"status": "ignored", "reason": "Job is not queued"}

        job.status = JobStatus.processing.value
        job.stage = "downloading"
        job.started_at = job.started_at or utcnow()
        job.updated_at = utcnow()
        document.status = DocumentStatus.processing.value
        document.updated_at = utcnow()
        session.add(job)
        session.add(document)
        session.commit()

        def update_status(stage: str, total_chunks: int | None = None, processed_chunks: int | None = None) -> None:
            with Session(engine) as progress_session:
                progress_job = progress_session.get(IngestionJob, UUID(job_id))
                progress_doc = progress_session.get(Document, UUID(document_id))
                if progress_job:
                    progress_job.stage = stage
                    if total_chunks is not None:
                        progress_job.total_chunks = total_chunks
                    if processed_chunks is not None:
                        progress_job.processed_chunks = processed_chunks
                    progress_job.updated_at = utcnow()
                    progress_session.add(progress_job)
                if progress_doc and stage == "completed":
                    progress_doc.status = DocumentStatus.completed.value
                    progress_doc.updated_at = utcnow()
                    progress_session.add(progress_doc)
                progress_session.commit()

        try:
            result = run_ingestion(
                document,
                get_storage(),
                get_embedding_adapter(),
                get_vector_adapter(),
                update_status,
            )
            with Session(engine) as completion_session:
                completed_job = completion_session.get(IngestionJob, UUID(job_id))
                completed_doc = completion_session.get(Document, UUID(document_id))
                completed_job.status = JobStatus.completed.value
                completed_job.stage = "completed"
                completed_job.total_chunks = result["total_chunks"]
                completed_job.processed_chunks = result["total_chunks"]
                completed_job.completed_at = utcnow()
                completed_job.updated_at = utcnow()
                completed_doc.status = DocumentStatus.completed.value
                completed_doc.total_pages = result["total_pages"]
                completed_doc.total_chunks = result["total_chunks"]
                completed_doc.updated_at = utcnow()
                completion_session.add(completed_job)
                completion_session.add(completed_doc)
                completion_session.commit()
            return result
        except UnsupportedPDFError as exc:
            with Session(engine) as failure_session:
                failed_job = failure_session.get(IngestionJob, UUID(job_id))
                failed_doc = failure_session.get(Document, UUID(document_id))
                failed_job.status = JobStatus.failed.value
                failed_job.stage = "extracting"
                failed_job.error_code = "UNSUPPORTED_PDF"
                failed_job.error_message = str(exc)
                failed_job.updated_at = utcnow()
                failed_doc.status = DocumentStatus.failed.value
                failed_doc.updated_at = utcnow()
                failure_session.add(failed_job)
                failure_session.add(failed_doc)
                failure_session.commit()
            return {"status": "failed", "error_code": "UNSUPPORTED_PDF"}
        except PermanentConfigurationError:
            with Session(engine) as failure_session:
                failed_job = failure_session.get(IngestionJob, UUID(job_id))
                failed_doc = failure_session.get(Document, UUID(document_id))
                failed_job.status = JobStatus.failed.value
                failed_job.error_code = "INGESTION_CONFIGURATION_ERROR"
                failed_job.error_message = "A required ingestion provider is not configured"
                failed_job.updated_at = utcnow()
                failed_doc.status = DocumentStatus.failed.value
                failed_doc.updated_at = utcnow()
                failure_session.add(failed_job)
                failure_session.add(failed_doc)
                failure_session.commit()
            return {"status": "failed", "error_code": "INGESTION_CONFIGURATION_ERROR"}
        except Exception as exc:
            logger.exception(
                "Ingestion attempt failed",
                extra={"job_id": job_id, "document_id": document_id, "retry_count": self.request.retries},
            )
            with Session(engine) as failure_session:
                failed_job = failure_session.get(IngestionJob, UUID(job_id))
                failed_doc = failure_session.get(Document, UUID(document_id))
                failed_job.retry_count += 1
                failed_job.updated_at = utcnow()
                if self.request.retries < settings.worker_max_retries:
                    failed_job.status = JobStatus.queued.value
                    failed_doc.status = DocumentStatus.queued.value
                    failed_doc.updated_at = utcnow()
                    failure_session.add(failed_doc)
                failure_session.add(failed_job)
                failure_session.commit()
            if self.request.retries < settings.worker_max_retries:
                backoff = min(300, 2 ** self.request.retries * 10)
                raise self.retry(
                    exc=exc,
                    countdown=random.uniform(backoff * 0.5, backoff),
                    max_retries=settings.worker_max_retries,
                )
            with Session(engine) as failure_session:
                failed_job = failure_session.get(IngestionJob, UUID(job_id))
                failed_doc = failure_session.get(Document, UUID(document_id))
                failed_job.status = JobStatus.failed.value
                failed_job.error_code = "TRANSIENT_INGESTION_ERROR"
                failed_job.error_message = "The ingestion provider or storage service was temporarily unavailable"
                failed_job.updated_at = utcnow()
                failed_doc.status = DocumentStatus.failed.value
                failed_doc.updated_at = utcnow()
                failure_session.add(failed_job)
                failure_session.add(failed_doc)
                failure_session.commit()
            return {"status": "failed", "error_code": "TRANSIENT_INGESTION_ERROR"}


@celery_app.task(name="app.workers.tasks.delete_document")
def delete_document(document_id: str, user_id: str | None = None) -> dict[str, Any]:
    with Session(engine) as session:
        document = session.get(Document, UUID(document_id))
        if not document:
            return {"status": "deleted"}
        if document.status == DocumentStatus.deleted.value:
            return {"status": "deleted"}
        storage_key = document.storage_key
        pinecone_deleted = document.pinecone_deleted
        s3_deleted = document.s3_deleted
        document.status = DocumentStatus.deleting.value
        document.updated_at = utcnow()
        session.add(document)
        session.commit()

    vector_adapter = get_vector_adapter()
    storage = get_storage()
    if not pinecone_deleted:
        vector_adapter.delete_by_document(document_id)
        with Session(engine) as session:
            current = session.get(Document, UUID(document_id))
            current.pinecone_deleted = True
            current.updated_at = utcnow()
            session.add(current)
            session.commit()
    if not s3_deleted:
        prefix = (
            f"{storage_key.rsplit('/', 1)[0]}/"
            if "/" in storage_key
            else storage_key
        )
        storage.delete_prefix(prefix)
        with Session(engine) as session:
            current = session.get(Document, UUID(document_id))
            current.s3_deleted = True
            current.updated_at = utcnow()
            session.add(current)
            session.commit()
    with Session(engine) as session:
        current = session.get(Document, UUID(document_id))
        current.status = DocumentStatus.deleted.value
        current.updated_at = utcnow()
        session.add(current)
        session.commit()
    return {"status": "deleted"}


@celery_app.task(name="app.workers.tasks.dispatch_outbox_events")
def dispatch_outbox_events() -> int:
    from app.workers.outbox_dispatcher import dispatch_pending_events

    return dispatch_pending_events()
