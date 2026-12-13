import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from database import now_iso
from routers import riders, orders, feedback
from services import delivery_automation as service, notification_service, conversation_service, ai_service
from tests.test_security_regressions import isolated
from whatsapp.base import IncomingMessage


@pytest.fixture
async def setup(isolated, monkeypatch):
    for module in (riders, orders, feedback, service, notification_service, conversation_service):
        monkeypatch.setattr(module, "db", isolated)
    monkeypatch.setattr(notification_service, "notify_status_change", AsyncMock())
    monkeypatch.setattr(service.whatsapp_service, "send_order_notification", AsyncMock(return_value=True))
    await isolated.restaurants.insert_one({"id": "r", "name": "Test"})
    await isolated.customers.insert_one({"id": "c", "restaurant_id": "r", "phone": "923001234567"})
    await isolated.conversations.insert_one({"id": "chat", "restaurant_id": "r", "customer_id": "c", "customer_phone": "923001234567", "provider": "simulator", "created_at": now_iso()})
    await isolated.orders.insert_one({"id": "o", "restaurant_id": "r", "order_number": 123, "customer_id": "c", "customer_phone": "923001234567", "customer_name": "Guest", "status": "Ready", "order_type": "delivery", "revision": 0, "status_history": [], "total": 100})
    return isolated


async def rider():
    return await riders.add_rider(riders.RiderBody(name="Ali Rider", phone="03001234567", plate="PRIVATE-123", notes="PRIVATE shift / emergency contact"), "r")


async def dispatch():
    r = await rider()
    return await orders.update_status("o", orders.StatusBody(status="Out for Delivery", rider_id=r["id"]), "r")


async def due(db):
    await dispatch()
    await service.process_one()
    await orders.update_status("o", orders.StatusBody(status="Delivered"), "r")
    await db.orders.update_one({"id": "o"}, {"$set": {"feedback_request.due_at": (service.utcnow() - timedelta(seconds=1)).isoformat()}})


async def test_rider_validation_and_tenant_edit(setup):
    r = await rider()
    assert r["phone"] == "923001234567"
    assert await riders.list_riders("other") == []
    with pytest.raises(HTTPException):
        await riders.edit_rider(r["id"], riders.RiderBody(name="Other", phone="03009999999"), "other")
    with pytest.raises(ValidationError):
        riders.RiderBody(name="Bad", phone="nonsense")
    edited = await riders.edit_rider(r["id"], riders.RiderBody(name="Ali", phone="+92 300 1234567", active=False), "r")
    assert not edited["active"]


@pytest.mark.parametrize("kind", ["missing", "foreign", "inactive"])
async def test_dispatch_requires_own_active_rider(setup, kind):
    r = await rider()
    if kind == "foreign": await setup.riders.update_one({"id": r["id"]}, {"$set": {"restaurant_id": "other"}})
    if kind == "inactive": await setup.riders.update_one({"id": r["id"]}, {"$set": {"active": False}})
    with pytest.raises(HTTPException):
        await orders.update_status("o", orders.StatusBody(status="Out for Delivery", rider_id=None if kind == "missing" else r["id"]), "r")
    assert (await setup.orders.find_one({"id": "o"}))["status"] == "Ready"


async def test_snapshot_privacy_and_simulator_send_once(setup):
    order = await dispatch()
    assert set(order["rider"]) == {"id", "name", "phone"}
    await setup.riders.update_one({"id": order["rider"]["id"]}, {"$set": {"name": "Changed", "active": False}})
    await asyncio.gather(*(service.process_one() for _ in range(8)))
    message = await setup.messages.find_one({"msg_type": "rider_notification"})
    assert "Ali Rider" in message["text"] and "+923001234567" in message["text"] and "PRIVATE" not in message["text"]
    assert await setup.messages.count_documents({"msg_type": "rider_notification"}) == 1
    service.whatsapp_service.send_order_notification.assert_not_called()
    await orders.update_status("o", orders.StatusBody(status="Out for Delivery"), "r")
    assert not await service.process_one()


async def test_status_guards_and_feedback_timing(setup):
    with pytest.raises(HTTPException): await orders.update_status("o", orders.StatusBody(status="Delivered"), "r")
    await dispatch()
    await service.process_one()
    order = await orders.update_status("o", orders.StatusBody(status="Delivered"), "r")
    from datetime import datetime
    assert datetime.fromisoformat(order["feedback_request"]["due_at"]) - datetime.fromisoformat(order["delivered_at"]) == timedelta(minutes=20)
    assert not await service.process_one()
    await setup.orders.update_one({"id": "o"}, {"$set": {"feedback_request.due_at": (service.utcnow() - timedelta(seconds=1)).isoformat()}})
    await service.recover_interrupted()
    await asyncio.gather(*(service.process_one() for _ in range(8)))
    assert await setup.messages.count_documents({"msg_type": "feedback_request"}) == 1
    order = await setup.orders.find_one({"id": "o"})
    assert order["feedback_request"]["state"] == "awaiting_reply"


async def test_feedback_capture_is_scoped_atomic_and_no_ai(setup, monkeypatch):
    await due(setup)
    await service.process_one()
    chat = await setup.conversations.find_one({"id": "chat"})
    assert await service.capture_feedback(chat, "add 5 burgers") is None
    assert "already answered" in await service.capture_feedback({**chat, "customer_id": "another"}, "Feedback #123: 5")
    assert "already answered" in await service.capture_feedback({**chat, "restaurant_id": "other"}, "Feedback #123: 5")
    generator = AsyncMock()
    monkeypatch.setattr(ai_service, "generate_reply", generator)
    reply = await conversation_service.handle_incoming(IncomingMessage(restaurant_id="r", customer_phone="923001234567", text="Feedback #123: 4 Achha khana", provider="simulator", message_id="test", timestamp=now_iso()))
    assert "4/5" in reply["text"]
    generator.assert_not_called()
    await service.capture_feedback(chat, "Feedback #123: 1 replacement")
    order = await setup.orders.find_one({"id": "o"})
    assert order["feedback"]["rating"] == 4 and order["feedback"]["comment"] == "Achha khana"
    report = await feedback.list_feedback("r", 1)
    assert report["summary"]["responses"] == 1 and report["summary"]["average"] == 4
    assert (await feedback.list_feedback("other", 1))["items"] == []


async def test_plain_rating_only_after_feedback_prompt(setup):
    await due(setup)
    await service.process_one()
    chat = await setup.conversations.find_one({"id": "chat"})
    assert await service.capture_feedback({**chat, "cart": [{"qty": 1}]}, "5") is None
    assert "5/5" in await service.capture_feedback(chat, "5 Very nice")


@pytest.mark.parametrize("condition,expected", [("disabled", "skipped"), ("no_chat", "skipped"), ("closed_window", "blocked"), ("paused", "blocked"), ("failed", "review_required"), ("exception", "review_required"), ("opt_out", "skipped"), ("old", "expired")])
async def test_feedback_failure_states_no_false_success(setup, condition, expected):
    await due(setup)
    if condition == "disabled": await feedback.update_automation(feedback.AutomationBody(feedback_enabled=False), "r")
    if condition == "no_chat": await setup.conversations.delete_one({"id": "chat"})
    if condition == "opt_out":
        chat = await setup.conversations.find_one({"id": "chat"})
        await service.capture_feedback(chat, "STOP FEEDBACK")
    if condition == "old": await setup.orders.update_one({"id": "o"}, {"$set": {"feedback_request.due_at": (service.utcnow()-timedelta(days=2)).isoformat()}})
    if condition in {"closed_window", "paused", "failed", "exception"}:
        await setup.orders.update_one({"id": "o"}, {"$set": {"messaging_provider": "meta"}})
        await setup.conversations.update_one({"id": "chat"}, {"$set": {"provider": "meta"}})
        await setup.whatsapp_connections.insert_one({"restaurant_id": "r", "provider": "meta", "enabled": condition != "paused"})
        await setup.messages.insert_one({"restaurant_id": "r", "conversation_id": "chat", "direction": "in", "provider": "meta", "created_at": (service.utcnow()-timedelta(hours=25 if condition == "closed_window" else 1)).isoformat()})
        service.whatsapp_service.send_order_notification.return_value = condition != "failed"
        if condition == "exception": service.whatsapp_service.send_order_notification.side_effect = RuntimeError("network")
    await service.process_one()
    assert (await setup.orders.find_one({"id": "o"}))["feedback_request"]["state"] == expected
    assert not await service.process_one()
    if expected in {"skipped", "blocked", "expired"}: service.whatsapp_service.send_order_notification.assert_not_called()


async def test_meta_dispatch_and_restart_uncertainty(setup):
    await dispatch()
    await setup.orders.update_one({"id": "o"}, {"$set": {"messaging_provider": "meta"}})
    await setup.conversations.update_one({"id": "chat"}, {"$set": {"provider": "meta"}})
    await setup.whatsapp_connections.insert_one({"restaurant_id": "r", "provider": "meta"})
    await setup.messages.insert_one({"restaurant_id": "r", "conversation_id": "chat", "direction": "in", "provider": "meta", "created_at": now_iso()})
    await service.process_one()
    args = service.whatsapp_service.send_order_notification.call_args.args
    assert args[:2] == ("r", "923001234567") and "Ali Rider" in args[2] and "PRIVATE" not in args[2]
    await setup.orders.update_one({"id": "o"}, {"$set": {"feedback_request": {"state": "processing"}}})
    await service.recover_interrupted()
    assert (await setup.orders.find_one({"id": "o"}))["feedback_request"]["state"] == "review_required"
    assert not await service.process_one()


async def test_pickup_cannot_assign_rider(setup):
    await setup.orders.update_one({"id": "o"}, {"$set": {"order_type": "pickup"}})
    with pytest.raises(HTTPException): await dispatch()


async def test_cancelled_dispatch_never_sent(setup):
    await dispatch()
    await orders.update_status("o", orders.StatusBody(status="Cancelled"), "r")
    await service.process_one()
    assert await setup.messages.count_documents({"msg_type": "rider_notification"}) == 0


async def test_original_simulator_never_becomes_live_send(setup):
    await dispatch()
    await setup.orders.update_one({"id": "o"}, {"$set": {"messaging_provider": "simulator"}})
    await setup.conversations.update_one({"id": "chat"}, {"$set": {"provider": "meta"}})
    await setup.whatsapp_connections.insert_one({"restaurant_id": "r", "provider": "meta"})
    await service.process_one()
    service.whatsapp_service.send_order_notification.assert_not_called()
