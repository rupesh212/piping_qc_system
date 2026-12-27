import uuid
from enum import Enum as PyEnum

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.core.time import utcnow_naive
from app.database import Base


class BatchType(str, PyEnum):
    linelist = "linelist"
    pms = "pms"


class UploadBatch(Base):
    __tablename__ = "upload_batches"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id = Column(String(100), unique=True, nullable=False, index=True)
    batch_type = Column(Enum(BatchType), nullable=False, index=True)
    file_name = Column(String(255), nullable=False)
    row_count = Column(Integer, nullable=False, default=0)
    uploaded_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = Column(DateTime, default=utcnow_naive, nullable=False, index=True)

    uploader = relationship("User")
