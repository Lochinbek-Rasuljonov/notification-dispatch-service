from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from datetime import datetime
from models import ChannelType, PriorityType, DeliveryStatus

class TemplateCreate(BaseModel):
    template_key: str
    subject_template: Optional[str] = None
    body_template: str

class TemplateResponse(BaseModel):
    id: int
    template_key: str
    subject_template: Optional[str]
    body_template: str
    created_at: datetime

    class Config:
        from_attributes = True

class NotificationRequest(BaseModel):
    recipient: str
    channel: ChannelType
    priority: PriorityType = PriorityType.MEDIUM
    template_key: str
    context: Dict[str, Any] = Field(default_factory=dict) # placeholders match template variables

class NotificationResponse(BaseModel):
    id: int
    recipient: str
    channel: ChannelType
    priority: PriorityType
    status: DeliveryStatus
    retry_count: int
    created_at: datetime

    class Config:
        from_attributes = True
