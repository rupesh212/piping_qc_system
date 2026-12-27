import uuid
from enum import Enum as PyEnum

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.core.time import utcnow_naive
from app.database import Base


class BOMValidationStatus(str, PyEnum):
    pending = "pending"
    valid = "valid"
    mismatch = "mismatch"


class BOMEntry(Base):
    __tablename__ = "bom_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    iso_id = Column(
        UUID(as_uuid=True),
        ForeignKey("iso_drawings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_no = Column(String, nullable=True)
    component_type = Column(String, nullable=False)
    description = Column(String, nullable=True)
    pipe_size = Column(String, nullable=True)
    spec = Column(String, nullable=True)
    material = Column(String, nullable=True)
    rating = Column(String, nullable=True)
    quantity = Column(Integer, nullable=False, default=1)
    validation_status = Column(String, nullable=False, default=BOMValidationStatus.pending.value)
    validation_message = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow_naive)

    iso = relationship("ISODrawing", back_populates="bom_entries")
