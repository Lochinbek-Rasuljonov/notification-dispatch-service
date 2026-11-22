import re
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic import EmailStr, TypeAdapter, ValidationError

from models import ChannelType, DeliveryStatus, PriorityType
from safety import UnsafeURL, check_webhook_url

PHONE = re.compile(r"^\+?[1-9]\d{6,14}$")
_email = TypeAdapter(EmailStr)


class TemplateCreate(BaseModel):
    template_key: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    subject_template: Optional[str] = Field(default=None, max_length=500)
    body_template: str = Field(min_length=1)


class TemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    template_key: str
    subject_template: Optional[str]
    body_template: str
    created_at: datetime


class NotificationRequest(BaseModel):
    recipient: str = Field(min_length=1, max_length=2000)
    channel: ChannelType
    priority: PriorityType = PriorityType.MEDIUM
    template_key: str
    context: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def recipient_fits_channel(self):
        if self.channel == ChannelType.EMAIL:
            try:
                _email.validate_python(self.recipient)
            except ValidationError:
                raise ValueError("recipient must be an email address for the email channel")
        elif self.channel == ChannelType.SMS:
            if not PHONE.match(self.recipient):
                raise ValueError("recipient must be a phone number in international format for the sms channel")
        else:
            try:
                check_webhook_url(self.recipient)
            except UnsafeURL as e:
                raise ValueError(f"webhook URL not allowed: {e}")
        return self


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    template_key: str
    recipient: str
    channel: ChannelType
    priority: PriorityType
    status: DeliveryStatus
    attempts: int
    error_message: Optional[str]
    created_at: datetime
    sent_at: Optional[datetime]
