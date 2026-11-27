import uuid
from sqlalchemy import Column, String, Text, TIMESTAMP, text
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class StyleEvent(Base):
    """Audit trail of what happened to a style. The style number is copied here so the
    history stays readable even after a style is deleted."""

    __tablename__ = "style_events"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tracker_id = Column(UUID(as_uuid=True), index=True)
    style_no = Column(String(100))
    event_type = Column(String(40), nullable=False)  # created, status, in_date, operator, pause, deleted
    detail = Column(Text)
    operator = Column(String(100))
    actor_email = Column(String(255))
    actor_name = Column(String(100))
    created_at = Column(TIMESTAMP(timezone=True), server_default=text("now()"), index=True)