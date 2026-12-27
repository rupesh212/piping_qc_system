from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class BOMEntryCreate(BaseModel):
    item_no: Optional[str] = None
    component_type: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    pipe_size: Optional[str] = None
    spec: Optional[str] = None
    material: Optional[str] = None
    rating: Optional[str] = None
    quantity: int = Field(default=1, ge=1)


class BOMEntryUpdate(BaseModel):
    item_no: Optional[str] = None
    component_type: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = None
    pipe_size: Optional[str] = None
    spec: Optional[str] = None
    material: Optional[str] = None
    rating: Optional[str] = None
    quantity: Optional[int] = Field(default=None, ge=1)


class BOMEntryOut(BaseModel):
    id: UUID
    iso_id: UUID
    item_no: Optional[str]
    component_type: str
    description: Optional[str]
    pipe_size: Optional[str]
    spec: Optional[str]
    material: Optional[str]
    rating: Optional[str]
    quantity: int
    validation_status: str
    validation_message: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class WeldCreate(BaseModel):
    weld_number: str = Field(..., min_length=1, max_length=50)
    weld_type: Optional[str] = None
    pipe_size: Optional[str] = None
    welder_stamp: Optional[str] = None
    ndt_method: Optional[str] = None
    ndt_status: Optional[str] = "pending"
    inspection_date: Optional[datetime] = None
    notes: Optional[str] = None


class WeldUpdate(BaseModel):
    weld_number: Optional[str] = Field(default=None, min_length=1, max_length=50)
    weld_type: Optional[str] = None
    pipe_size: Optional[str] = None
    welder_stamp: Optional[str] = None
    ndt_method: Optional[str] = None
    ndt_status: Optional[str] = None
    inspection_date: Optional[datetime] = None
    notes: Optional[str] = None


class WeldOut(BaseModel):
    id: UUID
    iso_id: UUID
    weld_number: str
    weld_type: Optional[str]
    pipe_size: Optional[str]
    welder_stamp: Optional[str]
    ndt_method: Optional[str]
    ndt_status: str
    inspection_date: Optional[datetime]
    notes: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class WeldListOut(BaseModel):
    iso_id: UUID
    total: int
    pending: int
    accepted: int
    rejected: int
    repair: int
    items: list[WeldOut]
