import re
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from auth import get_current_restaurant_id
from database import NO_ID, db, new_id, now_iso
from events import bus

router = APIRouter(prefix="/riders", tags=["riders"])


class RiderBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=8, max_length=25)
    vehicle: str = Field(default="Motorbike", max_length=60)
    plate: str = Field(default="", max_length=30)
    notes: str = Field(default="", max_length=1000)
    active: bool = True

    @field_validator("phone")
    @classmethod
    def phone_number(cls, value):
        value = re.sub(r"[\s()+-]", "", value)
        if value.startswith("03") and len(value) == 11:
            value = "92" + value[1:]
        if not re.fullmatch(r"[1-9][0-9]{7,14}", value):
            raise ValueError("Enter a valid mobile number, e.g. 03001234567 or +923001234567")
        return value


@router.get("")
async def list_riders(rid: str = Depends(get_current_restaurant_id)):
    return await db.riders.find({"restaurant_id": rid}, NO_ID).sort("name", 1).to_list(1000)


@router.post("")
async def add_rider(body: RiderBody, rid: str = Depends(get_current_restaurant_id)):
    rider = {**body.model_dump(), "id": new_id(), "restaurant_id": rid, "created_at": now_iso(), "updated_at": now_iso()}
    await db.riders.insert_one(dict(rider))
    await bus.publish(rid, "rider_update", {})
    return rider


@router.put("/{rider_id}")
async def edit_rider(rider_id: str, body: RiderBody, rid: str = Depends(get_current_restaurant_id)):
    rider = await db.riders.find_one_and_update({"id": rider_id, "restaurant_id": rid},
        {"$set": {**body.model_dump(), "updated_at": now_iso()}}, return_document=True, projection=NO_ID)
    if not rider:
        raise HTTPException(404, "Rider not found")
    await bus.publish(rid, "rider_update", {})
    return rider
