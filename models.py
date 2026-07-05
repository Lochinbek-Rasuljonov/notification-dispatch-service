from sqlalchemy import Column, Integer, String, DateTime, Enum, JSON, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from database import Base

class ChannelType(str, enum.Enum):
    EMAIL = "email"
    SMS = "sms"
    WEBHOOK = "webhook"

class PriorityType(str, enum.Enum):
    HIGH = "high"       # Triggered instantly
    MEDIUM = "medium"   # Processed sequentially
    LOW = "low"         # Processed during low-load times

class DeliveryStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SENT = "sent"
    FAILED = "failed"

class NotificationTemplate(Base):
    __tablename__ = "notification_templates"
    id = Column(Integer, primary_key=True, index=True)
    template_key = Column(String, unique=True, index=True, nullable=False)
    subject_template = Column(String, nullable=True) # Used for email
    body_template = Column(String, nullable=False)    # HTML or text template with {{ placeholders }}
    created_at = Column(DateTime, default=datetime.utcnow)

class NotificationLog(Base):
    __tablename__ = "notification_logs"
    id = Column(Integer, primary_key=True, index=True)
    recipient = Column(String, nullable=False)  # email address, phone number or webhook URL
    channel = Column(Enum(ChannelType), nullable=False)
    priority = Column(Enum(PriorityType), default=PriorityType.MEDIUM, nullable=False)
    status = Column(Enum(DeliveryStatus), default=DeliveryStatus.PENDING, nullable=False)
    payload = Column(JSON, nullable=True)       # Dynamic template context vars
    error_message = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)
    retry_count = Column(Integer, default=0)
