import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    # Actor who triggered the event
    actor_name = Column(String(120), nullable=False, default="System")
    actor_role = Column(String(40), nullable=False, default="system")

    # Classification: 'In-Date Status' | 'SMV & Downtime' | 'Status Cycle' | 'Operator' | 'CRUD & Schedule' | 'Cycle Rollover'
    category = Column(String(50), nullable=False, index=True)
    severity = Column(String(20), nullable=False, default="info")  # 'info' | 'success' | 'warning' | 'alert'

    # Linked entities
    tracker_id = Column(String(64), nullable=True, index=True)
    style_no = Column(String(100), nullable=True, index=True)
    operator = Column(String(120), nullable=True, index=True)

    # SMV & Timer Snapshots at the exact moment of mutation
    smv_hours = Column(Float, nullable=True)
    smv_remaining_sec = Column(Integer, nullable=True)
    downtime_sec = Column(Integer, nullable=False, default=0)

    # Human-readable audit description
    action_title = Column(String(200), nullable=False)
    detail = Column(Text, nullable=False)