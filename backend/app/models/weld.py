import uuid
from enum import Enum as PyEnum

from sqlalchemy import Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.core.time import utcnow_naive
from app.database import Base


class NDTStatus(str, PyEnum):
    pending = "pending"
    accepted = "accepted"
    rejected = "rejected"
    repair = "repair"


class Weld(Base):
    __tablename__ = "welds"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    iso_id = Column(
        UUID(as_uuid=True),
        ForeignKey("iso_drawings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weld_number = Column(String, nullable=False)
    weld_type = Column(String, nullable=True)
    pipe_size = Column(String, nullable=True)
    welder_stamp = Column(String, nullable=True)
    ndt_method = Column(String, nullable=True)
    ndt_status = Column(String, nullable=False, default=NDTStatus.pending.value)
    inspection_date = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)

    iso = relationship("ISODrawing", back_populates="welds")
