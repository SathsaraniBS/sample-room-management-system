import uuid
from sqlalchemy import Boolean, Column, Float, Integer, String, Text, TIMESTAMP, text
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base

class SampleRoomTracker(Base):
    __tablename__ = "sample_room_trackers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    forecast_month = Column(String(50))
    forecast_or_late_add = Column(String(50))
    merch = Column(String(100))
    direct_or_sub = Column(String(50))
    dev_house = Column(String(100))
    garment_tech = Column(String(100))
    operator = Column(String(100))
    product_type = Column(String(100))
    customer = Column(String(100))
    style_no = Column(String(100), nullable=False)
    description = Column(Text)
    sample_type = Column(String(100))
    size_details = Column(String(100))
    forecasted_qty = Column(String(50))
    seven_percent_planned = Column(String(50))
    sample_room_in_date = Column(String(50))
    in_date_status = Column(String(100))
    actual_in_date = Column(String(50))
    planned_sample_finish_date = Column(String(50))
    actual_sample_finished_date = Column(String(50))
    status = Column(String(50), default='Pending')

    # 'development' (Development Sample) or 'bulk' (Bulk Style). Decides the planning %.
    style_category = Column(
        String(20), nullable=False, default="development", server_default=text("'development'")
    )
    # Incentive criticality of the style: 1, 1.5 or 2.
    criticality = Column(Float, nullable=False, default=1.0, server_default=text("1"))

    # Timers. The server keeps these, the browser only displays them.
    smv_minutes = Column(Float)  # SMV in minutes per piece, typed by the user
    # Planned hours = SAH / planning %. The SMV Countdown counts down from this.
    # (Older styles still hold the hours that were typed by hand.)
    smv_hours = Column(Float)
    started_at = Column(TIMESTAMP(timezone=True))
    ended_at = Column(TIMESTAMP(timezone=True))
    segment_started_at = Column(TIMESTAMP(timezone=True))  # start of the current running / paused segment
    work_seconds = Column(Integer, nullable=False, default=0, server_default=text("0"))
    down_seconds = Column(Integer, nullable=False, default=0, server_default=text("0"))
    is_paused = Column(Boolean, nullable=False, default=False, server_default=text("false"))