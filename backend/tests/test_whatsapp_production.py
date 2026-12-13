import asyncio
import hashlib
import hmac
import json
from unittest.mock import AsyncMock
import httpx
import pytest
from fastapi import FastAPI
from tests.test_security_regressions import isolated
from routers import webhooks, whatsapp
from services import whatsapp_inbox, startup_checks
from whatsapp import meta
from whatsapp.base import IncomingMessage
import database

@pytest.fixture
def app(isolated, monkeypatch):
    for module in (webhooks, whatsapp, whatsapp_inbox, startup_checks, meta, database):
        monkeypatch.setattr(module, "db", isolated)
    app = FastAPI()
    app.include_router(webhooks.router)
    app.include_router(whatsapp.router)
    app.dependency_overrides[whatsapp.get_current_restaurant_id] = lambda: "r"
    return app

async def setup(db):
    await db.whatsapp_connections.insert_one({"restaurant_id": "r", "provider": "meta", "meta_phone_number_id": "123",
        "meta_app_secret": "secret", "meta_verify_token": "verify", "meta_access_token": "tenant-token", "enabled": True})

def payload(phone="123", mid="m1"):
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
        "metadata": {"phone_number_id": phone},
        "messages": [{"id": mid, "from": "923000000001", "type": "text", "text": {"body": "hello"}}]}}]}]}

async def post(client, body, secret="secret"):
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return await client.post("/webhooks/whatsapp/meta", content=raw, headers={"x-hub-signature-256": sig})

async def test_signed_webhook_deduplicates_without_inline_ai(app, isolated, monkeypatch):
    await setup(isolated)
    handler = AsyncMock()
    monkeypatch.setattr(whatsapp_inbox.conversation_service, "handle_incoming", handler)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        responses = await asyncio.gather(*(post(c, payload()) for _ in range(12)))
        assert all(r.status_code == 200 for r in responses)
    assert await isolated.whatsapp_inbox.count_documents({}) == 1
    handler.assert_not_called()
    assert await whatsapp_inbox.process_one()
    assert not await whatsapp_inbox.process_one()
    handler.assert_awaited_once()

@pytest.mark.parametrize("case", ["bad_signature", "unknown_phone", "missing_phone", "missing_secret"])
async def test_forged_webhook_rejected(app, isolated, case):
    await setup(isolated)
    body = payload()
    if case == "unknown_phone": body = payload("999")
    if case == "missing_phone": body = payload(None)
    if case == "missing_secret": await isolated.whatsapp_connections.update_one({}, {"$unset": {"meta_app_secret": ""}})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        response = await post(c, body, "wrong" if case == "bad_signature" else "secret")
    assert response.status_code in {400, 401}
    assert await isolated.whatsapp_inbox.count_documents({}) == 0

async def test_verification_requires_nonempty_tenant_token(app, isolated):
    await setup(isolated)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        for token in ("", "wrong"):
            assert (await c.get("/webhooks/whatsapp/meta", params={"hub.mode": "subscribe", "hub.verify_token": token, "hub.challenge": "abc"})).status_code == 403
        r = await c.get("/webhooks/whatsapp/meta", params={"hub.mode": "subscribe", "hub.verify_token": "verify", "hub.challenge": "abc"})
        assert r.status_code == 200 and r.text == "abc"

async def test_other_webhooks_fail_closed(app, monkeypatch):
    monkeypatch.delenv("EVOLUTION_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("WHATSAPP_GATEWAY_SECRET", raising=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        for provider in ("baileys", "evolution"):
            assert (await c.post(f"/webhooks/whatsapp/{provider}/r", json={})).status_code == 401

async def test_secret_preservation_url_validation_and_unique_phone(app, isolated):
    await setup(isolated)
    await startup_checks.ensure_indexes()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.put("/whatsapp/meta", json={"meta_verify_token": "", "meta_access_token": ""})).status_code == 200
        conn = await isolated.whatsapp_connections.find_one({})
        assert conn["meta_verify_token"] == "verify" and conn["meta_access_token"] == "tenant-token"
        assert (await c.put("/whatsapp/meta", json={"meta_graph_api_url": "https://evil.example/v21.0"})).status_code == 422
        await isolated.whatsapp_connections.insert_one({"restaurant_id": "other", "meta_phone_number_id": "456"})
        assert (await c.put("/whatsapp/meta", json={"meta_phone_number_id": "456"})).status_code == 409

async def test_uncertain_processing_requires_review(app, isolated, monkeypatch):
    await setup(isolated)
    handler = AsyncMock(side_effect=RuntimeError("may have created order"))
    monkeypatch.setattr(whatsapp_inbox.conversation_service, "handle_incoming", handler)
    await whatsapp_inbox.enqueue(IncomingMessage("r", "meta", "923000000001", "m1", "hello", "now"))
    await whatsapp_inbox.process_one()
    assert (await isolated.whatsapp_inbox.find_one({}))["state"] == "review_required"
    assert not await whatsapp_inbox.process_one()
    handler.assert_awaited_once()

async def test_paused_connection_preserves_message_for_review(app, isolated):
    await setup(isolated)
    await isolated.whatsapp_connections.update_one({}, {"$set": {"enabled": False}})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await post(c, payload())).status_code == 200
    assert await isolated.whatsapp_inbox.count_documents({"state": "pending"}) == 1
    await whatsapp_inbox.process_one()
    assert await isolated.whatsapp_inbox.count_documents({"state": "review_required"}) == 1

async def test_meta_verifies_real_response_and_no_global_fallback(app, monkeypatch):
    monkeypatch.setenv("META_ACCESS_TOKEN", "global")
    monkeypatch.setenv("META_PHONE_NUMBER_ID", "999")
    assert not meta.MetaCloudProvider("r", {})._configured()
    original = httpx.AsyncClient
    responses = [httpx.Response(401, json={"error": {"code": 190}}), httpx.Response(200, json={"id": "123", "display_phone_number": "+923000000001"})]
    def handler(request):
        assert request.url.host == "graph.facebook.com"
        assert request.headers["authorization"] == "Bearer tenant"
        return responses.pop(0)
    monkeypatch.setattr(meta.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    provider = meta.MetaCloudProvider("r", {"meta_access_token": "tenant", "meta_phone_number_id": "123"})
    assert (await provider.connect()).status == "disconnected"
    assert (await provider.connect()).status == "connected"
    assert not await meta.MetaCloudProvider("r", {"enabled": False}).send_message("123", "hi")

async def test_order_numbers_unique_under_concurrency(app, isolated):
    await startup_checks.ensure_indexes()
    numbers = await asyncio.gather(*(database.next_order_number("r") for _ in range(30)))
    assert sorted(numbers) == list(range(1001, 1031))

def test_production_environment_fails_closed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_URL", "http://localhost")
    with pytest.raises(RuntimeError):
        startup_checks.validate_environment()
    monkeypatch.setenv("APP_URL", "https://orders.example.com")
    monkeypatch.setenv("CORS_ORIGINS", "https://orders.example.com")
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.setenv("SEED_DEMO", "false")
    startup_checks.validate_environment()

async def test_entire_batch_verified_before_writes(app, isolated):
    await setup(isolated)
    body = payload()
    body["entry"].extend(payload("999")["entry"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await post(c, body)).status_code == 401
    assert await isolated.whatsapp_inbox.count_documents({}) == 0

async def test_signed_delivery_events_deduplicate(app, isolated):
    await setup(isolated)
    body = payload()
    value = body["entry"][0]["changes"][0]["value"]
    value.pop("messages")
    value["statuses"] = [{"id": "out1", "status": "read", "timestamp": "123"}]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        assert (await post(c, body)).status_code == 200
        assert (await post(c, body)).status_code == 200
        value["statuses"][0]["status"] = "sent"
        assert (await post(c, body)).status_code == 200
    assert await isolated.whatsapp_delivery_events.count_documents({}) == 2
    assert await isolated.whatsapp_delivery_events.count_documents({"status": "read"}) == 1

async def test_human_reply_failure_visible_and_simulator_never_sends(app, isolated, monkeypatch):
    from routers import conversations
    monkeypatch.setattr(conversations, "db", isolated)
    app.include_router(conversations.router)
    sender = AsyncMock(return_value=False)
    monkeypatch.setattr(conversations.whatsapp_service, "send_human_reply", sender)
    await isolated.conversations.insert_one({"id": "c", "restaurant_id": "r", "customer_id": "u", "customer_phone": "123", "provider": "meta"})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        response = await c.post("/conversations/c/reply", json={"text": "hello"})
        assert response.status_code == 502
        assert (await isolated.messages.find_one({}))["delivery_status"] == "failed"
        sender.reset_mock()
        await isolated.conversations.update_one({}, {"$set": {"provider": "simulator"}})
        assert (await c.post("/conversations/c/reply", json={"text": "test"})).status_code == 200
        sender.assert_not_called()

async def test_send_acceptance_is_not_delivery(app, isolated, monkeypatch):
    original = httpx.AsyncClient
    responses = [httpx.Response(200, json={"messages": [{"id": "wamid.out"}]}), httpx.Response(400, json={"error": {"code": 131047, "message": "private detail"}})]
    monkeypatch.setattr(meta.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(lambda request: responses.pop(0)), **kw))
    provider = meta.MetaCloudProvider("r", {"meta_access_token": "secret-token", "meta_phone_number_id": "123", "enabled": True})
    assert await provider.send_message("923000000001", "hello")
    assert not await provider.send_message("923000000001", "hello")
    records = await isolated.whatsapp_outbound.find({}, {"_id": 0}).to_list(10)
    assert records[0]["status"] == "accepted"
    assert records[1]["status"] == "failed" and records[1]["error_code"] == 131047
    assert "secret-token" not in str(records) and "private detail" not in str(records)
