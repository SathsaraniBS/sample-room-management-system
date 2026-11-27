from sqlalchemy import TIMESTAMP, Column, String, func
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base


class AppSetting(Base):
    """Small key/value store for settings an admin can change."""

    __tablename__ = "app_settings"

    key = Column(String(100), primary_key=True)
    value = Column(JSONB, nullable=False)
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now())
    updated_by = Column(String(255))