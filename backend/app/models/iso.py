import uuid
from enum import Enum as PyEnum

from sqlalchemy import Boolean, Column, DateTime, Enum, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.core.time import utcnow_naive
from app.database import Base


class ISOStatus(str, PyEnum):
    pending = "pending"
    queued = "queued"
    processing = "processing"
    processed = "processed"
    error = "error"


class ISODrawing(Base):
    __tablename__ = "iso_drawings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    file_name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    project_name = Column(String, nullable=False, default="")
    line_number = Column(String, nullable=True)
    pipe_size = Column(String, nullable=True)
    spec = Column(String, nullable=True)
    weld_count = Column(Integer, nullable=True)
    raw_ocr_text = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    ocr_confidence = Column(JSON, nullable=True)
    ocr_provider = Column(String, nullable=True, default="tesseract")
    ocr_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    revision = Column(String, nullable=True)
    schedule = Column(String, nullable=True)
    design_pressure = Column(String, nullable=True)
    design_temperature = Column(String, nullable=True)
    from_equipment = Column(String, nullable=True)
    to_equipment = Column(String, nullable=True)
    supersedes_id = Column(UUID(as_uuid=True), ForeignKey("iso_drawings.id", ondelete="SET NULL"), nullable=True)
    is_superseded = Column(Boolean, nullable=False, default=False, server_default="false")
    status = Column(Enum(ISOStatus), default=ISOStatus.pending, nullable=False)
    created_at = Column(DateTime, default=utcnow_naive)
    processed_at = Column(DateTime, nullable=True)

    uploader = relationship("User", back_populates="iso_drawings")
    validation_results = relationship("ValidationResult", back_populates="iso")
    line_list_entries = relationship("LineListEntry", back_populates="iso")
    bom_entries = relationship("BOMEntry", back_populates="iso", cascade="all, delete-orphan")
    welds = relationship("Weld", back_populates="iso", cascade="all, delete-orphan")
    supersedes = relationship("ISODrawing", remote_side=[id], uselist=False)
