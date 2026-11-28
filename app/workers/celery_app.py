from celery import Celery

from app.core.config import get_settings


settings = get_settings()
celery_app = Celery(
    "research_rag",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    task_default_retry_delay=10,
    beat_schedule={
        "dispatch-outbox-events": {
            "task": "app.workers.tasks.dispatch_outbox_events",
            "schedule": 5.0,
        },
    },
)
