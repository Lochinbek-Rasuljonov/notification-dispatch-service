from celery import Celery
import asyncio
import httpx
from database import async_session
from sqlalchemy import select, update
from models import NotificationLog, NotificationTemplate, DeliveryStatus, ChannelType
from datetime import datetime
import re

celery_app = Celery("tasks", broker="redis://redis:6379/0", backend="redis://redis:6379/0")

# Define priority queues
celery_app.conf.task_routes = {
    "tasks.dispatch_notification_high": {"queue": "high"},
    "tasks.dispatch_notification_medium": {"queue": "medium"},
    "tasks.dispatch_notification_low": {"queue": "low"},
}

def render_template(template_str: str, context: dict) -> str:
    # Basic regex-based template renderer to replace {{ key }} with value
    rendered = template_str
    for key, val in context.items():
        rendered = re.sub(r"{{\s*" + key + r"\s*}}", str(val), rendered)
    # Clean up un-substituted parameters
    rendered = re.sub(r"{{\s*.*?\s*}}", "", rendered)
    return rendered

async def execute_delivery(log: NotificationLog, template: NotificationTemplate):
    body = render_template(template.body_template, log.payload or {})
    subject = render_template(template.subject_template or "", log.payload or {})
    
    if log.channel == ChannelType.WEBHOOK:
        # Perform actual HTTP POST call to the webhook endpoint URL
        async with httpx.AsyncClient() as client:
            response = await client.post(
                log.recipient, 
                json={"subject": subject, "body": body, "created_at": log.created_at.isoformat()},
                timeout=10.0
            )
            if response.status_code >= 400:
                raise Exception(f"Webhook delivered failed with HTTP {response.status_code}")
    elif log.channel == ChannelType.EMAIL:
        # Simulating SMTP email dispatch
        print(f"SMTP SEND: to={log.recipient} subject='{subject}' body='{body[:50]}...'")
        await asyncio.sleep(0.5) # Simulate latency
    elif log.channel == ChannelType.SMS:
        # Simulating SMS Gateway dispatch
        print(f"SMS SEND: to={log.recipient} body='{body[:30]}...'")
        await asyncio.sleep(0.2)
    else:
        raise Exception(f"Unsupported delivery channel: {log.channel}")

async def process_notification(log_id: int):
    async with async_session() as session:
        # Fetch log and template
        query = select(NotificationLog).where(NotificationLog.id == log_id)
        result = await session.execute(query)
        log = result.scalar_one_or_none()
        
        if not log:
            return "Log not found"

        log.status = DeliveryStatus.PROCESSING
        await session.commit()

        template_key = log.payload.get("_template_key")
        t_query = select(NotificationTemplate).where(NotificationTemplate.template_key == template_key)
        t_result = await session.execute(t_query)
        template = t_result.scalar_one_or_none()

        if not template:
            log.status = DeliveryStatus.FAILED
            log.error_message = "Template not found"
            await session.commit()
            return "Template not found"

        try:
            # Deliver notification
            await execute_delivery(log, template)
            
            # Update log as successfully sent
            log.status = DeliveryStatus.SENT
            log.sent_at = datetime.utcnow()
            await session.commit()
            return f"Notification {log_id} delivered successfully"
        except Exception as e:
            # Handle failure & increment retry count
            log.retry_count += 1
            if log.retry_count >= 3:
                log.status = DeliveryStatus.FAILED
                log.error_message = str(e)
            else:
                log.status = DeliveryStatus.PENDING # Available for retry
                # Queue a delayed retry task
                retry_delay = 30 * (2 ** log.retry_count) # Exponential backoff: 60s, 120s
                if log.priority == "high":
                    dispatch_notification_high.apply_async((log_id,), countdown=retry_delay)
                elif log.priority == "low":
                    dispatch_notification_low.apply_async((log_id,), countdown=retry_delay)
                else:
                    dispatch_notification_medium.apply_async((log_id,), countdown=retry_delay)
            await session.commit()
            raise e

# --- TASK ROUTERS (Celery Bindings) ---
@celery_app.task(bind=True, max_retries=3)
def dispatch_notification_high(self, log_id: int):
    loop = asyncio.get_event_loop()
    if loop.is_closed():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(process_notification(log_id))
    except Exception as exc:
        raise self.retry(exc=exc, countdown=60)

@celery_app.task(bind=True, max_retries=3)
def dispatch_notification_medium(self, log_id: int):
    loop = asyncio.get_event_loop()
    if loop.is_closed():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(process_notification(log_id))
    except Exception as exc:
        raise self.retry(exc=exc, countdown=120)

@celery_app.task(bind=True, max_retries=3)
def dispatch_notification_low(self, log_id: int):
    loop = asyncio.get_event_loop()
    if loop.is_closed():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(process_notification(log_id))
    except Exception as exc:
        raise self.retry(exc=exc, countdown=300)
