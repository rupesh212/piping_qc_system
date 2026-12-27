from datetime import datetime
from typing import Any, Optional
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
    revision: Optional[str] = None
    schedule: Optional[str] = None
    design_pressure: Optional[str] = None
    design_temperature: Optional[str] = None
    from_equipment: Optional[str] = None
    to_equipment: Optional[str] = None
    supersedes_id: Optional[UUID] = None
    is_superseded: bool = False
    ocr_provider: Optional[str] = None
    ocr_attempts: int = 0
    ocr_confidence: Optional[dict[str, float]] = None
    error_message: Optional[str] = None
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
    revision: Optional[str] = None
    schedule: Optional[str] = None
    design_pressure: Optional[str] = None
    design_temperature: Optional[str] = None
    from_equipment: Optional[str] = None
    to_equipment: Optional[str] = None
    supersedes_id: Optional[UUID] = None


class BatchValidateRequest(BaseModel):
    iso_ids: Optional[list[UUID]] = None


class ISOListOut(BaseModel):
    total: int
    skip: int
    limit: int
    items: list[ISOOut]


class ISOStatusOut(BaseModel):
    id: UUID
    status: ISOStatus
    ocr_provider: Optional[str] = None
    ocr_attempts: int = 0
    error_message: Optional[str] = None
    ocr_confidence: Optional[dict[str, float]] = None
    processed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ISODiffField(BaseModel):
    field: str
    old_value: Any = None
    new_value: Any = None


class ISODiffOut(BaseModel):
    base_iso_id: UUID
    compare_iso_id: UUID
    base_revision: Optional[str] = None
    compare_revision: Optional[str] = None
    changed_fields: list[ISODiffField]
    validation_summary: dict[str, dict[str, int]]
