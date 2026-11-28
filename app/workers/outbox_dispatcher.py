import json
import logging
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.db.database import engine
from app.db.models import OutboxEvent
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def dispatch_pending_events(limit: int = 100) -> int:
    dispatched = 0
    with Session(engine) as session:
        events = session.exec(
            select(OutboxEvent)
            .where(OutboxEvent.dispatched.is_(False))
            .order_by(OutboxEvent.created_at)
            .limit(limit)
        ).all()
        for event in events:
            try:
                payload = json.loads(event.payload)
                task_name = (
                    "app.workers.tasks.delete_document"
                    if event.event_type == "document.delete"
                    else "app.workers.tasks.ingest_document"
                )
                celery_app.send_task(task_name, kwargs=payload)
                event.dispatched = True
                event.attempts += 1
                event.last_error = None
                event.dispatched_at = datetime.now(timezone.utc)
                session.add(event)
                dispatched += 1
            except Exception:
                event.attempts += 1
                event.last_error = "Queue dispatch failed"
                session.add(event)
                logger.exception("Failed to dispatch outbox event", extra={"event_id": str(event.id)})
        session.commit()
    return dispatched
