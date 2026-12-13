from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import get_current_restaurant_id, get_current_user
from models.manual_order import ManualOrderBody
from services import manual_order_service
from database import NO_ID, clean, clean_list, db, now_iso
from events import bus
from services import notification_service
from services import delivery_automation
from services.order_service import ORDER_STATUSES, allowed_statuses
from services.order_amendment_service import revision_filter

router = APIRouter(prefix="/orders", tags=["orders"])


class StatusBody(BaseModel):
    status: str
    rider_id: str | None = None


@router.get("")
async def list_orders(rid: str = Depends(get_current_restaurant_id), status: str | None = None):
    query = {"restaurant_id": rid}
    if status:
        query["status"] = status
    return clean_list(await db.orders.find(query, NO_ID).sort("created_at", -1).to_list(500))


@router.post("/manual/preview")
async def preview_manual(body: ManualOrderBody, rid: str = Depends(get_current_restaurant_id)):
    return await manual_order_service.prepare(rid, body)

@router.post("/manual")
async def create_manual(body: ManualOrderBody, rid: str = Depends(get_current_restaurant_id), user: dict = Depends(get_current_user)):
    return await manual_order_service.create(rid, user["id"], body)

@router.post("/{order_id}/edit-preview")
async def preview_edit(order_id: str, body: ManualOrderBody, rid: str = Depends(get_current_restaurant_id)):
    existing = await manual_order_service.get_existing(rid, order_id)
    return await manual_order_service.prepare(rid, body, existing)

@router.put("/{order_id}/details")
async def edit_details(order_id: str, body: ManualOrderBody, rid: str = Depends(get_current_restaurant_id), user: dict = Depends(get_current_user)):
    return await manual_order_service.edit(rid, user["id"], order_id, body)


@router.get("/{order_id}")
async def get_order(order_id: str, rid: str = Depends(get_current_restaurant_id)):
    order = clean(await db.orders.find_one({"id": order_id, "restaurant_id": rid}, NO_ID))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.patch("/{order_id}/status")
async def update_status(order_id: str, body: StatusBody, rid: str = Depends(get_current_restaurant_id)):
    if body.status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    order = clean(await db.orders.find_one({"id": order_id, "restaurant_id": rid}, NO_ID))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if body.status not in allowed_statuses(order.get("order_type")):
        raise HTTPException(status_code=400, detail=f"'{body.status}' is not valid for a {order.get('order_type')} order")
    if body.status == order["status"]:
        return order
    flow=allowed_statuses(order.get("order_type"))
    if order["status"] in {"Cancelled","Delivered","Picked Up"} or (body.status != "Cancelled" and flow.index(body.status) <= flow.index(order["status"])):
        raise HTTPException(409, "Order status cannot move backwards or reopen a closed order")
    stamp=now_iso()
    changes = {"status": body.status, "updated_at": stamp}
    if body.status == "Out for Delivery":
        rider = await db.riders.find_one({"id": body.rider_id, "restaurant_id": rid, "active": True}, NO_ID) if body.rider_id else None
        if not rider:
            raise HTTPException(400, "Select an active delivery rider before dispatching this order.")
        changes.update({"rider": {k: rider[k] for k in ("id", "name", "phone")}, "dispatched_at": stamp,
                        "rider_notification": {"state": "pending", "created_at": stamp}})
    if body.status == "Delivered":
        if order["status"] != "Out for Delivery":
            raise HTTPException(409, "Dispatch the order with a rider before marking it delivered.")
        changes.update({"delivered_at": stamp, "feedback_request": delivery_automation.feedback_job(stamp)})
    updated=await db.orders.find_one_and_update(revision_filter(order), {"$set":changes,"$inc":{"revision":1},"$push":{"status_history":{"status":body.status,"at":stamp}}},return_document=True,projection=NO_ID)
    if not updated:
        raise HTTPException(409, "Order changed. Refresh and review before updating its status.")
    if body.status == "Cancelled":
        await db.customers.update_one({"id":order["customer_id"],"restaurant_id":rid},{"$inc":{"total_spent":-order["total"]}})
    order=updated
    await bus.publish(rid, "order_update", {"order": order})
    if body.status != "Out for Delivery":
        await notification_service.notify_status_change(order, body.status)
    return order
