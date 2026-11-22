import asyncio
import logging
import os

from celery import Celery
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.pool import NullPool

import delivery
from database import make_engine
from models import DeliveryStatus, NotificationLog, NotificationTemplate, utcnow

log = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
celery_app = Celery("tasks", broker=REDIS_URL, backend=REDIS_URL)
celery_app.conf.task_acks_late = True  # a worker that crashes mid-task doesn't lose the message
celery_app.conf.worker_prefetch_multiplier = 1


def max_attempts() -> int:
    return int(os.getenv("MAX_DELIVERY_ATTEMPTS", "3"))


def backoff_seconds(retries_done: int) -> int:
    """30 s, 60 s, 120 s, ... (base delay doubles after every failed attempt)."""
    return int(os.getenv("RETRY_BASE_SECONDS", "30")) * 2**retries_done


async def process_notification(log_id: int, engine=None) -> str:
    """Try to deliver one notification once. Returns "sent", "retry", "failed" or "skipped"."""
    own_engine = engine is None
    engine = engine or make_engine(poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            entry = await session.scalar(select(NotificationLog).where(NotificationLog.id == log_id).with_for_update())
            if entry is None or entry.status in (DeliveryStatus.SENT, DeliveryStatus.FAILED):
                return "skipped"  # already finished: a duplicate task never sends twice
            template = await session.scalar(
                select(NotificationTemplate).where(NotificationTemplate.template_key == entry.template_key)
            )
            entry.attempts += 1
            entry.status = DeliveryStatus.PROCESSING
            await session.commit()

            try:
                if template is None:
                    raise delivery.DeliveryError("Template no longer exists")
                subject = delivery.render_template(template.subject_template or "", entry.context)
                body = delivery.render_template(template.body_template, entry.context)
                await delivery.SENDERS[entry.channel.value](entry.recipient, subject, body)
            except Exception as e:  # any failure counts as a failed attempt
                entry.error_message = str(e)[:2000]
                final = template is None or entry.attempts >= max_attempts()
                entry.status = DeliveryStatus.FAILED if final else DeliveryStatus.PENDING
                await session.commit()
                log.warning("Notification %s attempt %s failed: %s", log_id, entry.attempts, e)
                return "failed" if final else "retry"

            entry.status = DeliveryStatus.SENT
            entry.sent_at = utcnow()
            entry.error_message = None
            await session.commit()
            return "sent"
    finally:
        if own_engine:
            await engine.dispose()


@celery_app.task(bind=True, name="tasks.dispatch_notification", max_retries=None)
def dispatch_notification(self, log_id: int) -> str:
    outcome = asyncio.run(process_notification(log_id))
    if outcome == "retry":
        # The only place a retry is scheduled; the attempt count in the database decides when to stop
        raise self.retry(countdown=backoff_seconds(self.request.retries))
    return outcome


def enqueue(log_id: int, priority: str) -> None:
    dispatch_notification.apply_async((log_id,), queue=priority)
