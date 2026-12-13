from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from auth import get_current_restaurant_id
from database import NO_ID, db
from events import bus
from services import delivery_automation

router = APIRouter(prefix="/feedback", tags=["feedback"])


class AutomationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feedback_enabled: bool


@router.get("/automation")
async def get_automation(rid: str = Depends(get_current_restaurant_id)):
    return await delivery_automation.settings(rid)


@router.put("/automation")
async def update_automation(body: AutomationBody, rid: str = Depends(get_current_restaurant_id)):
    await db.restaurants.update_one({"id": rid}, {"$set": body.model_dump()})
    await bus.publish(rid, "delivery_update", {})
    return await delivery_automation.settings(rid)


@router.get("")
async def list_feedback(rid: str = Depends(get_current_restaurant_id), page: int = Query(1, ge=1)):
    query = {"restaurant_id": rid, "feedback_request": {"$exists": True}}
    projection = {"_id": 0, "id": 1, "order_number": 1, "customer_name": 1, "rider": 1, "delivered_at": 1, "feedback_request": 1, "feedback": 1}
    rows = await db.orders.find(query, projection).sort("delivered_at", -1).skip((page - 1) * 25).to_list(25)
    stats = await db.orders.aggregate([{"$match": {"restaurant_id": rid, "feedback.rating": {"$exists": True}}},
        {"$group": {"_id": None, "responses": {"$sum": 1}, "average": {"$avg": "$feedback.rating"},
                     "low_ratings": {"$sum": {"$cond": [{"$lte": ["$feedback.rating", 2]}, 1, 0]}}}}]).to_list(1)
    return {"items": rows, "total": await db.orders.count_documents(query), "page": page,
            "summary": stats[0] if stats else {"responses": 0, "average": None, "low_ratings": 0}}
