import enum
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, Enum, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def utcnow() -> datetime:
    """Naive UTC time, to match the TIMESTAMP WITHOUT TIME ZONE columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ChannelType(str, enum.Enum):
    EMAIL = "email"
    SMS = "sms"
    WEBHOOK = "webhook"


class PriorityType(str, enum.Enum):
    # Each priority has its own Celery queue and worker, so urgent messages never wait behind bulk ones
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class DeliveryStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SENT = "sent"
    FAILED = "failed"


class NotificationTemplate(Base):
    __tablename__ = "notification_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    template_key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    subject_template: Mapped[Optional[str]] = mapped_column(String(500))  # used for email
    body_template: Mapped[str] = mapped_column(Text)  # text with {{ placeholders }}
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    template_key: Mapped[str] = mapped_column(String(100), index=True)
    recipient: Mapped[str] = mapped_column(String(2000))  # email address, phone number or webhook URL
    channel: Mapped[ChannelType] = mapped_column(Enum(ChannelType, name="channel_type"))
    priority: Mapped[PriorityType] = mapped_column(Enum(PriorityType, name="priority_type"), default=PriorityType.MEDIUM)
    status: Mapped[DeliveryStatus] = mapped_column(
        Enum(DeliveryStatus, name="delivery_status"), default=DeliveryStatus.PENDING, index=True
    )
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # values for the placeholders
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
