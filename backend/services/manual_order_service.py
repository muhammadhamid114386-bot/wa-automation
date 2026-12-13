"""Staff order entry with trusted menu pricing and retry-safe order identities."""
import hashlib
import json
import re
from copy import deepcopy
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from database import NO_ID, db, new_id, now_iso, next_order_number
from events import bus
from services import order_service
from services.order_amendment_service import revision_filter

EDITABLE = {"New", "Confirmed", "Preparing", "Ready"}

def phone_number(value):
    phone = re.sub(r"[ +()\-]", "", value)
    if phone and not re.fullmatch(r"[1-9][0-9]{6,14}", phone):
        raise HTTPException(422, "Enter a phone number with country code, for example 923001234567.")
    return phone

def operation_id(rid, request_id):
    return hashlib.sha256(f"{rid}:{request_id}".encode()).hexdigest()

def request_fingerprint(body):
    return hashlib.sha256(json.dumps(body.model_dump(mode="json", exclude={"expected_total"}), sort_keys=True).encode()).hexdigest()

async def get_existing(rid, order_id):
    order = await db.orders.find_one({"restaurant_id": rid, "id": order_id}, NO_ID)
    if not order:
        raise HTTPException(404, "Order not found")
    return order

async def prepare(rid, body, existing=None):
    restaurant = await db.restaurants.find_one({"id": rid}, NO_ID)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    if not body.customer_name:
        raise HTTPException(422, "Customer name is required")
    if existing:
        if existing["status"] not in EDITABLE:
            raise HTTPException(409, "Dispatched or closed orders cannot be edited.")
        if existing.get("revision", 0) != body.revision:
            raise HTTPException(409, "Order changed. Reload and review the latest order before editing.")
    if not restaurant.get(f"{body.order_type}_enabled", True):
        raise HTTPException(422, f"{body.order_type.title()} orders are disabled in restaurant settings.")
    phone = phone_number(body.customer_phone)
    if existing and phone != phone_number(existing.get("customer_phone") or ""):
        raise HTTPException(422, "The customer phone cannot be changed on an existing order.")
    zone = None
    if body.order_type == "delivery":
        if not phone or len(body.address) < 8:
            raise HTTPException(422, "Delivery requires a customer phone and a complete address.")
        zone = order_service.find_zone(restaurant, body.address)
        if order_service.zones_enabled(restaurant) and not zone and restaurant.get("restrict_to_zones", True):
            raise HTTPException(422, "Address is outside the configured delivery areas.")
    menu = {item["id"]: item async for item in db.menu_items.find({"restaurant_id": rid}, NO_ID)}
    lines, seen = [], set()
    for selection in body.items:
        if selection.existing_line is not None:
            index = selection.existing_line
            if not existing or index >= len(existing["items"]) or index in seen:
                raise HTTPException(422, "Existing receipt line is invalid or duplicated.")
            line = deepcopy(existing["items"][index])
            if line["item_id"] != selection.item_id:
                raise HTTPException(422, "Receipt item does not match the original line.")
            seen.add(index)
            line["qty"] = selection.qty
            lines.append(line)
            continue
        item = menu.get(selection.item_id)
        if not item or not item.get("available", True):
            raise HTTPException(422, "An item is unavailable or does not belong to this restaurant.")
        variant = next((v for v in item.get("variants", []) if v["name"] == selection.variant), None)
        if (item.get("variants") and not variant) or (selection.variant and not variant):
            raise HTTPException(422, f"Choose a valid variant for {item['name']}.")
        if len(selection.addons) != len(set(selection.addons)):
            raise HTTPException(422, "Choose each add-on only once.")
        addons = []
        for name in selection.addons:
            addon = next((a for a in item.get("addons", []) if a["name"] == name), None)
            if not addon:
                raise HTTPException(422, f"An add-on for {item['name']} is no longer available.")
            addons.append(addon)
        price = round(float(variant["price"] if variant else item["price"]) + sum(float(a["price"]) for a in addons), 2)
        label = item["name"] + (f" ({variant['name']})" if variant else "") + (f" + {', '.join(selection.addons)}" if addons else "")
        lines.append({"item_id": item["id"], "name": label, "qty": selection.qty, "unit_price": price,
                      "variant": selection.variant, "addons": selection.addons})
    totals = order_service.compute_totals(restaurant, lines, body.order_type, zone)
    if totals["subtotal"] < order_service.min_order_for(restaurant, zone):
        raise HTTPException(422, f"Minimum order amount is {order_service.min_order_for(restaurant, zone):g}.")
    return {**totals, **order_service.estimate_eta(restaurant, body.order_type, zone),
        "customer_name": body.customer_name, "customer_phone": phone, "contact_number": phone,
        "order_type": body.order_type, "address": body.address if body.order_type == "delivery" else None,
        "notes": body.notes}

async def sync_customer(order, event_id, delta, new=False):
    # Applied marker and increment are one atomic document update. A retried request
    # can repair a failure between saving the order and updating customer totals.
    await db.customers.update_one(
        {"id": order["customer_id"], "restaurant_id": order["restaurant_id"], "staff_events": {"$ne": event_id}},
        {"$inc": {"total_spent": delta, "total_orders": 1 if new else 0},
         "$addToSet": {"staff_events": event_id},
         "$max": {"last_order_at": order["created_at"]}})

async def create(rid, user_id, body):
    key = operation_id(rid, body.request_id)
    previous = await db.orders.find_one({"_id": key, "restaurant_id": rid}, NO_ID)
    fingerprint = request_fingerprint(body)
    if previous:
        if previous.get("staff_request_fingerprint") != fingerprint:
            raise HTTPException(409, f"This request already created order #{previous['order_number']}. Open that order to edit it.")
        await sync_customer(previous, key, previous.get("manual_initial_total", previous["total"]), new=True)
        await bus.publish(rid, "new_order", {"order": previous})
        return previous
    prepared = await prepare(rid, body)
    if body.expected_total is None or abs(prepared["total"] - body.expected_total) > 0.001:
        raise HTTPException(409, "Review the latest total before creating this order.")
    phone = prepared["customer_phone"]
    customer = await db.customers.find_one({"restaurant_id": rid, "phone": phone}, NO_ID) if phone else None
    if not customer:
        customer_key = "staff:" + hashlib.sha256(f"{rid}:{phone or key}".encode()).hexdigest()
        await db.customers.update_one({"_id": customer_key}, {"$setOnInsert": {
            "id": customer_key, "restaurant_id": rid, "phone": phone, "name": prepared["customer_name"],
            "total_orders": 0, "total_spent": 0, "created_at": now_iso()}}, upsert=True)
        customer = await db.customers.find_one({"_id": customer_key}, NO_ID)
    stamp = now_iso()
    order = {"id": new_id(), "restaurant_id": rid, "customer_id": customer["id"], "conversation_id": None,
        "order_number": await next_order_number(rid), **prepared, "source": "manual", "created_by": user_id,
        "status": "New", "revision": 0, "manual_initial_total": prepared["total"], "staff_request_fingerprint": fingerprint, "status_history": [{"status": "New", "at": stamp, "actor": "staff"}],
        "created_at": stamp, "updated_at": stamp}
    try:
        await db.orders.insert_one({"_id": key, **order})
    except DuplicateKeyError:
        order = await db.orders.find_one({"_id": key, "restaurant_id": rid}, NO_ID)
        if order.get("staff_request_fingerprint") != fingerprint:
            raise HTTPException(409, "This request already created an order with different details.")
    await sync_customer(order, key, order.get("manual_initial_total", order["total"]), new=True)
    await bus.publish(rid, "new_order", {"order": order})
    return order

async def edit(rid, user_id, order_id, body):
    existing = await get_existing(rid, order_id)
    key = operation_id(rid, f"edit:{order_id}:{body.request_id}")
    applied = next((a for a in existing.get("amendments", []) if a["id"] == key), None)
    if applied:
        if applied.get("request_fingerprint") != request_fingerprint(body):
            raise HTTPException(409, "This edit was already saved with different details. Reload the order before making another change.")
        await sync_customer(existing, key, applied["after_total"] - applied["before_total"])
        await bus.publish(rid, "order_update", {"order": existing})
        return existing
    if not body.reason:
        raise HTTPException(422, "Add a short reason for the change.")
    prepared = await prepare(rid, body, existing)
    if body.expected_total is None or abs(prepared["total"] - body.expected_total) > 0.001:
        raise HTTPException(409, "Review the latest total before saving.")
    stamp = now_iso()
    amendment = {"id": key, "request_fingerprint": request_fingerprint(body), "actor": "staff", "actor_id": user_id, "at": stamp, "summary": "Staff updated order: " + body.reason,
        "before_total": existing["total"], "after_total": prepared["total"], "before_items": existing["items"],
        "after_items": prepared["items"], "before_address": existing.get("address"), "after_address": prepared["address"],
        "before_notes": existing.get("notes", ""), "after_notes": prepared["notes"]}
    updated = await db.orders.find_one_and_update(revision_filter(existing),
        {"$set": {**prepared, "updated_at": stamp}, "$inc": {"revision": 1}, "$push": {"amendments": amendment}},
        projection=NO_ID, return_document=True)
    if not updated:
        latest = await get_existing(rid, order_id)
        if any(a["id"] == key for a in latest.get("amendments", [])):
            return await edit(rid, user_id, order_id, body)
        raise HTTPException(409, "Order changed while saving. Reload before editing.")
    await sync_customer(updated, key, prepared["total"] - existing["total"])
    await bus.publish(rid, "order_update", {"order": updated})
    return updated
