from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

class ManualLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=100)
    qty: int = Field(strict=True, ge=1, le=99)
    variant: str | None = Field(default=None, max_length=100)
    addons: list[str] = Field(default_factory=list, max_length=20)
    existing_line: int | None = Field(default=None, strict=True, ge=0)

class ManualOrderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    customer_name: str = Field(min_length=1, max_length=100)
    customer_phone: str = Field(default="", max_length=30)
    order_type: Literal["pickup", "delivery"]
    address: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=1000)
    items: list[ManualLine] = Field(min_length=1, max_length=50)
    expected_total: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    revision: int = Field(default=0, ge=0)
    reason: str = Field(default="", max_length=300)

    @field_validator("customer_name", "address", "notes", "reason")
    @classmethod
    def trim(cls, value):
        return value.strip()
