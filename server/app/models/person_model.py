import uuid
from sqlalchemy import Column, String, TIMESTAMP, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class Person(Base):
    """A merchandiser or a garment tech. The kind column tells which one."""

    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("kind", "name", name="uq_people_kind_name"),)

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    kind = Column(String(20), nullable=False, index=True)  # "merchandiser" or "garment_tech"
    name = Column(String(100), nullable=False)
    created_at = Column(TIMESTAMP(timezone=True), server_default=text("now()"))