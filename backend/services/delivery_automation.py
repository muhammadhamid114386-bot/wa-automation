"""Durable per-order delivery jobs; uncertain sends are never blindly replayed."""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from tenancy import each_tenant
from database import NO_ID, db, new_id, now_iso
from events import bus
from whatsapp.service import whatsapp_service

logger = logging.getLogger(__name__)
DELAY_MINUTES = 20


def utcnow():
    return datetime.now(timezone.utc)


def feedback_job(stamp):
    return {"state": "scheduled", "due_at": (datetime.fromisoformat(stamp) + timedelta(minutes=DELAY_MINUTES)).isoformat()}


async def settings(rid):
    restaurant = await db.restaurants.find_one({"id": rid}, NO_ID) or {}
    return {"feedback_enabled": restaurant.get("feedback_enabled", True), "delay_minutes": DELAY_MINUTES}


async def finish(order, field, state, **extra):
    await db.orders.update_one({"id": order["id"], "restaurant_id": order["restaurant_id"], f"{field}.state": "processing"},
        {"$set": {f"{field}.{k}": v for k, v in {"state": state, "updated_at": now_iso(), **extra}.items()}})
    await bus.publish(order["restaurant_id"], "delivery_update", {})


async def deliver(order, field):
    rid = order["restaurant_id"]
    from services.subscription_service import status_for
    subscription = await db.subscriptions.find_one({"restaurant_id": rid}, NO_ID)
    if subscription and status_for(subscription) in {"EXPIRED", "SUSPENDED"}:
        return await finish(order, field, "blocked", reason="Restaurant subscription is inactive.")
    if field == "feedback_request" and not (await settings(rid))["feedback_enabled"]:
        return await finish(order, field, "skipped", reason="Feedback automation was switched off.")
    if field == "feedback_request" and datetime.fromisoformat(order[field]["due_at"]) <= utcnow() - timedelta(hours=24):
        return await finish(order, field, "expired", reason="Feedback request became too old while the service was unavailable.")
    if order.get("status") == "Cancelled":
        return await finish(order, field, "skipped", reason="Order was cancelled.")
    # Never send an old dispatch notification after an order has already arrived.
    if field == "rider_notification" and order.get("status") != "Out for Delivery":
        return await finish(order, field, "skipped", reason="Order is no longer out for delivery.")
    conversation = await db.conversations.find_one({"restaurant_id": rid, "customer_id": order["customer_id"],
        "customer_phone": order.get("customer_phone")}, NO_ID, sort=[("created_at", -1)])
    if not conversation:
        return await finish(order, field, "skipped", reason="No matching WhatsApp customer chat. Ask the customer to message the restaurant first.")
    if field == "feedback_request" and conversation.get("feedback_opt_out"):
        return await finish(order, field, "skipped", reason="Customer opted out of feedback requests.")
    provider = order.get("messaging_provider")
    if not provider and order.get("source") != "manual":
        original = await db.messages.find_one({"restaurant_id": rid, "conversation_id": conversation["id"], "direction": "in",
            "created_at": {"$lte": order.get("created_at", "")}}, NO_ID, sort=[("created_at", -1)])
        provider = (original or {}).get("provider", "simulator")
    provider = provider or conversation.get("provider", "simulator")
    if provider != "simulator" and conversation.get("provider") != provider:
        return await finish(order, field, "blocked", reason="The order's messaging channel changed. Review the customer chat.")
    if provider != "simulator":
        config = await db.whatsapp_connections.find_one({"restaurant_id": rid}, NO_ID) or {}
        if config.get("provider") != provider or config.get("enabled") is False:
            return await finish(order, field, "blocked", reason="WhatsApp connection is paused or changed.")
        latest = await db.messages.find_one({"restaurant_id": rid, "conversation_id": conversation["id"], "direction": "in", "provider": provider}, NO_ID, sort=[("created_at", -1)])
        if not latest or datetime.fromisoformat(latest["created_at"]) <= utcnow() - timedelta(hours=24):
            return await finish(order, field, "blocked", reason="WhatsApp reply window closed. An approved template is required.")
    if field == "rider_notification":
        rider = order["rider"]
        text = f"Order #{order['order_number']} is out for delivery! 🛵\nRider: {rider['name']}\nContact: +{rider['phone']}"
    else:
        text = (f"Order #{order['order_number']} kaisa laga? ⭐ Rate your experience from 1–5 (5 = excellent).\n"
                f"Reply: Feedback #{order['order_number']}: 5\nYou can add a short comment. / Apni raye bhi likh sakte hain.\nTo stop feedback requests, reply STOP FEEDBACK.")
    message = {"id": new_id(), "restaurant_id": rid, "conversation_id": conversation["id"], "customer_id": order["customer_id"],
        "direction": "out", "sender": "system", "text": text, "msg_type": field, "provider": provider,
        "order_id": order["id"], "created_at": now_iso(), "delivery_status": "pending"}
    await db.messages.insert_one(dict(message))
    await bus.publish(rid, "message", {"conversation_id": conversation["id"], "message": message})
    accepted = provider == "simulator" or await whatsapp_service.send_order_notification(rid, order["customer_phone"], text)
    delivery = "accepted" if accepted else "failed"
    await db.messages.update_one({"id": message["id"]}, {"$set": {"delivery_status": delivery}})
    message["delivery_status"] = delivery
    if accepted:
        await finish(order, field, "awaiting_reply" if field == "feedback_request" else "accepted", sent_at=now_iso(),
                     conversation_id=conversation["id"], provider=provider)
    else:
        await finish(order, field, "review_required", reason="Provider did not confirm acceptance. Review the conversation before contacting the customer.")
    await bus.publish(rid, "message", {"conversation_id": conversation["id"], "message": message})


async def process_one():
    await db.orders.update_many({"feedback_request.state": "awaiting_reply", "feedback_request.sent_at": {"$lte": (utcnow() - timedelta(hours=24)).isoformat()}},
        {"$set": {"feedback_request.state": "expired", "feedback_request.reason": "No feedback received within 24 hours."}})
    for field, query in (("rider_notification", {"rider_notification.state": "pending"}),
                         ("feedback_request", {"feedback_request.state": "scheduled", "feedback_request.due_at": {"$lte": now_iso()}})):
        order = await db.orders.find_one_and_update(query,
            {"$set": {f"{field}.state": "processing", f"{field}.started_at": now_iso()}}, return_document=True, projection=NO_ID)
        if order:
            try:
                await deliver(order, field)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Delivery automation requires review for order %s", order["id"])
                await finish(order, field, "review_required", reason="Send outcome is uncertain. Review the conversation; automatic retry is disabled.")
            return True
    return False


async def capture_feedback(conversation, text):
    if text.strip().upper() == "STOP FEEDBACK":
        await db.conversations.update_one({"id": conversation["id"], "restaurant_id": conversation["restaurant_id"]}, {"$set": {"feedback_opt_out": True}})
        return "Feedback requests have been switched off for you. You can still message us about your orders."
    # Explicit order reference avoids treating a new order's quantity as a rating.
    match = re.fullmatch(r"\s*feedback\s*#?(\d{1,12})\s*:\s*([1-5])(?:\s+(.{0,1000}))?\s*", text, re.I | re.S)
    if not match and not conversation.get("cart"):
        bare = re.fullmatch(r"\s*([1-5])(?:\s+(.{0,1000}))?\s*", text, re.S)
        if bare:
            latest = await db.messages.find_one({"restaurant_id": conversation["restaurant_id"], "conversation_id": conversation["id"], "direction": "out"}, NO_ID, sort=[("created_at", -1)])
            if latest and latest.get("msg_type") == "feedback_request" and latest.get("delivery_status") == "accepted":
                target = await db.orders.find_one({"id": latest.get("order_id"), "restaurant_id": conversation["restaurant_id"]}, NO_ID)
                if target:
                    text = f"Feedback #{target['order_number']}: {text.strip()}"
                    match = re.fullmatch(r"feedback\s*#?(\d{1,12})\s*:\s*([1-5])(?:\s+(.{0,1000}))?\s*", text, re.I | re.S)
    if not match:
        return None
    number, rating, comment = match.groups()
    query = {"restaurant_id": conversation["restaurant_id"], "customer_id": conversation["customer_id"],
        "customer_phone": conversation["customer_phone"], "order_number": int(number), "status": "Delivered",
        "feedback_request.conversation_id": conversation["id"], "feedback_request.state": "awaiting_reply",
        "feedback_request.provider": conversation.get("provider", "simulator"),
        "feedback_request.sent_at": {"$gt": (utcnow() - timedelta(hours=24)).isoformat()}, "feedback": {"$exists": False}}
    feedback = {"rating": int(rating), "comment": (comment or "").strip(), "received_at": now_iso()}
    order = await db.orders.find_one_and_update(query, {"$set": {"feedback": feedback, "feedback_request.state": "received"}}, projection=NO_ID, return_document=True)
    if not order:
        return "This feedback request is already answered or no longer active. Please contact our team if you need help."
    await bus.publish(conversation["restaurant_id"], "delivery_update", {})
    return f"Shukriya! Order #{number} ki {rating}/5 rating aur aapki raye save ho gayi hai."


async def recover_interrupted():
    # Single API process, as required by the existing realtime/inbox architecture.
    for field in ("rider_notification", "feedback_request"):
        await db.orders.update_many({f"{field}.state": "processing"}, {"$set": {f"{field}.state": "review_required",
            f"{field}.reason": "Service restarted during send. Review the conversation before contacting the customer."}})


async def run():
    await each_tenant(db, recover_interrupted)
    while True:
        try:
            if not await each_tenant(db, process_one):
                await asyncio.sleep(5)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("Delivery automation worker temporarily unavailable")
            await asyncio.sleep(5)
