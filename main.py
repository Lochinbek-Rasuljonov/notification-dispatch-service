from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List

from database import get_db, Base, engine
from models import NotificationTemplate, NotificationLog, DeliveryStatus
from schemas import TemplateCreate, TemplateResponse, NotificationRequest, NotificationResponse
from tasks import dispatch_notification_high, dispatch_notification_medium, dispatch_notification_low

app = FastAPI(title="Notification Dispatch Service")

# Startup DB Initialization
@app.on_event("startup")
async def startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

# --- TEMPLATE ENDPOINTS ---
@app.post("/templates", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_template(t_in: TemplateCreate, db: AsyncSession = Depends(get_db)):
    query = select(NotificationTemplate).where(NotificationTemplate.template_key == t_in.template_key)
    result = await db.execute(query)
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Template key already exists")
    
    template = NotificationTemplate(
        template_key=t_in.template_key,
        subject_template=t_in.subject_template,
        body_template=t_in.body_template
    )
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return template

@app.get("/templates", response_model=List[TemplateResponse])
async def list_templates(db: AsyncSession = Depends(get_db)):
    query = select(NotificationTemplate)
    result = await db.execute(query)
    return result.scalars().all()

# --- DISPATCH ENDPOINTS ---
@app.post("/dispatch", response_model=NotificationResponse, status_code=status.HTTP_202_ACCEPTED)
async def dispatch_notification(req: NotificationRequest, db: AsyncSession = Depends(get_db)):
    # Verify template exists
    query = select(NotificationTemplate).where(NotificationTemplate.template_key == req.template_key)
    result = await db.execute(query)
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail=f"Template '{req.template_key}' not found")

    # Embed template key in context for the worker
    payload = req.context.copy()
    payload["_template_key"] = req.template_key

    # Save log entry
    log = NotificationLog(
        recipient=req.recipient,
        channel=req.channel,
        priority=req.priority,
        status=DeliveryStatus.PENDING,
        payload=payload
    )
    db.add(log)
    await db.commit()
    await db.refresh(log)

    # Route task to appropriate Celery priority queue
    if req.priority == "high":
        dispatch_notification_high.delay(log.id)
    elif req.priority == "low":
        dispatch_notification_low.delay(log.id)
    else:
        dispatch_notification_medium.delay(log.id)

    return log

@app.get("/status/{log_id}", response_model=NotificationResponse)
async def get_status(log_id: int, db: AsyncSession = Depends(get_db)):
    query = select(NotificationLog).where(NotificationLog.id == log_id)
    result = await db.execute(query)
    log = result.scalar_one_or_none()
    if not log:
        raise HTTPException(status_code=404, detail="Notification log not found")
    return log
