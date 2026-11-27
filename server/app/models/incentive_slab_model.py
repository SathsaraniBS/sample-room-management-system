import uuid

from sqlalchemy import Column, Numeric, String, text
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base


class IncentiveSlab(Base):
    """One row of the incentive scheme: efficiency band -> rupees per day, for each criticality.

    Loaded from server/data/incentive_slabs.csv by seed_incentive_slabs.py.
    """

    __tablename__ = "incentive_slabs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    category = Column(String(10), nullable=False)  # SAMPLE (development sample) or BULK
    min_eff = Column(Numeric(6, 2), nullable=False)  # efficiency %, inclusive
    max_eff = Column(Numeric(6, 2))  # efficiency %, exclusive. NULL = open ended
    rate_crit_1 = Column(Numeric(8, 2), nullable=False)
    rate_crit_1_5 = Column(Numeric(8, 2), nullable=False)
    rate_crit_2 = Column(Numeric(8, 2), nullable=False)
    rating_label = Column(String(20), nullable=False, default="", server_default="")