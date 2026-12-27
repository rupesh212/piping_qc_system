from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel

from app.models.iso import ISOStatus


class ISOOut(BaseModel):
    id: UUID
    file_name: str
    project_name: str
    line_number: Optional[str]
    pipe_size: Optional[str]
    spec: Optional[str]
    weld_count: Optional[int]
    status: ISOStatus
    created_at: datetime
    processed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class ISODetailOut(ISOOut):
    raw_ocr_text: Optional[str] = None


class ISOUpdate(BaseModel):
    project_name: Optional[str] = None
    line_number: Optional[str] = None
    pipe_size: Optional[str] = None
    spec: Optional[str] = None
    weld_count: Optional[int] = None


class BatchValidateRequest(BaseModel):
    iso_ids: Optional[list[UUID]] = None


class ISOListOut(BaseModel):
    total: int
    skip: int
    limit: int
    items: list[ISOOut]
