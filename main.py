import hmac
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

import tasks
from database import Base, engine, get_db
from models import DeliveryStatus, NotificationLog, NotificationTemplate
from schemas import NotificationRequest, NotificationResponse, TemplateCreate, TemplateResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        # Several API workers start at once; the lock lets one create the tables at a time
        await conn.execute(text("SELECT pg_advisory_xact_lock(727274)"))
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(title="Notification Dispatch Service", lifespan=lifespan)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(key: str | None = Security(api_key_header)) -> None:
    expected = os.getenv("API_KEY")
    if not expected:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="API_KEY is not configured")
    if not key or not hmac.compare_digest(key, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing X-API-Key")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/templates", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_api_key)])
async def create_template(t_in: TemplateCreate, db: AsyncSession = Depends(get_db)):
    template = NotificationTemplate(**t_in.model_dump())
    db.add(template)
    try:
        await db.commit()
    except IntegrityError:
        raise HTTPException(status_code=400, detail="Template key already exists")
    return template


@app.get("/templates", response_model=list[TemplateResponse], dependencies=[Depends(require_api_key)])
async def list_templates(db: AsyncSession = Depends(get_db)):
    return (await db.scalars(select(NotificationTemplate).order_by(NotificationTemplate.id))).all()


@app.post("/dispatch", response_model=NotificationResponse, status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(require_api_key)])
async def dispatch_notification(req: NotificationRequest, db: AsyncSession = Depends(get_db)):
    exists = await db.scalar(select(NotificationTemplate.id).where(NotificationTemplate.template_key == req.template_key))
    if not exists:
        raise HTTPException(status_code=404, detail=f"Template '{req.template_key}' not found")

    entry = NotificationLog(
        template_key=req.template_key,
        recipient=req.recipient,
        channel=req.channel,
        priority=req.priority,
        status=DeliveryStatus.PENDING,
        context=req.context,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    try:
        tasks.enqueue(entry.id, req.priority.value)
    except Exception as e:
        # The queue is down: mark the entry failed so it doesn't stay "pending" forever
        entry.status = DeliveryStatus.FAILED
        entry.error_message = f"Could not queue the notification: {e}"[:2000]
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"The queue is unavailable, notification {entry.id} was not sent. Please try again.",
        )
    return entry


@app.get("/status/{log_id}", response_model=NotificationResponse, dependencies=[Depends(require_api_key)])
async def get_status(log_id: int, db: AsyncSession = Depends(get_db)):
    entry = await db.get(NotificationLog, log_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return entry
