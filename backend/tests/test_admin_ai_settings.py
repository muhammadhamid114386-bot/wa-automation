import json
import httpx
import pytest
from fastapi import FastAPI
import auth
from routers import admin, restaurant
from services import ai_settings_service as settings
from models.admin import RestaurantCreate
from models.ai_settings import AISettingsUpdate
from tests.test_security_regressions import isolated

@pytest.fixture
async def setup(isolated, monkeypatch):
    monkeypatch.setattr(admin, "db", isolated)
    monkeypatch.setattr(settings, "db", isolated)
    await isolated.users.insert_one({"id":"admin", "email":"admin@test.local", "role":"SUPER_ADMIN"})
    await isolated.users.insert_one({"id":"owner", "email":"owner@test.local", "role":"RESTAURANT_ADMIN", "restaurant_id":"r"})
    app = FastAPI()
    app.include_router(admin.router, prefix="/api")
    app.include_router(restaurant.router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.headers["Authorization"] = "Bearer " + auth.create_access_token("admin", "admin@test.local")
        yield isolated, c

async def test_create_independent_keys_and_edit_without_secret_exposure(setup):
    db, c = setup
    ids = []
    for n in (1,2):
        r = await c.post("/api/admin/restaurants", json={"restaurant_name":f"Client {n}", "owner_name":"Owner", "email":f"client{n}@example.com", "start_date":"2026-09-19", "ai_settings":{"api_key":f"private-key-{n}"}})
        assert r.status_code == 200, r.text
        assert "private-key" not in r.text
        ids.append(r.json()["restaurant"]["id"])
    path = f"/api/admin/restaurants/{ids[0]}/ai-settings"
    assert (await c.get(path)).json()["has_api_key"]
    assert "private-key" not in (await c.get(path)).text
    r = await c.put(path,json={"api_key":"   "})
    assert r.status_code == 200, r.text
    assert (await db.ai_settings.find_one({"restaurant_id":ids[0]}))["api_key"] == "private-key-1"
    assert (await db.ai_settings.find_one({"restaurant_id":ids[1]}))["api_key"] == "private-key-2"
    assert (await c.put(path,json={"api_key":"replacement"})).status_code == 200
    assert (await db.ai_settings.find_one({"restaurant_id":ids[0]}))["api_key"] == "replacement"
    assert (await c.put(path,json={"remove_api_key":True})).json()["has_api_key"] is False
    logs = await db.audit_logs.find({}).to_list(100)
    assert "replacement" not in json.dumps(logs, default=str)
    assert "private-key" not in json.dumps(logs, default=str)

async def test_permissions_and_provider_change(setup):
    db,c=setup
    path="/api/admin/restaurants/r/ai-settings"
    assert (await c.get(path)).status_code == 404
    await db.restaurants.insert_one({"id":"r", "name":"Test"})
    assert (await c.put(path,json={"api_key":"secret"})).status_code == 200
    assert (await c.put(path,json={"personality":"Admin cannot edit behavior"})).status_code == 422
    assert (await c.put(path,json={"api_key":"secret","remove_api_key":True})).status_code == 400
    admin_header=c.headers["Authorization"]
    c.headers["Authorization"]="Bearer " + auth.create_access_token("owner","owner@test.local")
    assert (await c.get(path)).status_code == 403
    assert (await c.put(path,json={"api_key":"hacked"})).status_code == 403
    tenant="/api/restaurant/ai-settings"
    assert "secret" not in (await c.get(tenant)).text
    for body in ({"api_key":"hacked"},{"remove_api_key":True},{"max_upsell_attempts":9}):
        assert (await c.put(tenant,json=body)).status_code == 422
    assert (await c.put(tenant,json={"personality":"Warm","language_behavior":"Urdu"})).status_code == 200
    assert (await db.ai_settings.find_one({"restaurant_id":"r"}))["api_key"] == "secret"
    changed=await c.put(tenant,json={"provider":"tabiai","model":"custom-model"})
    assert changed.status_code == 200
    assert changed.json()["key_matches_provider"] is False
    from services.ai_service import resolve_llm
    assert resolve_llm(await db.ai_settings.find_one({"restaurant_id":"r"}))[1] == ""
    c.headers["Authorization"]=admin_header
    assert (await c.put(path,json={"api_key":"new-provider-key"})).json()["key_matches_provider"] is True
    assert resolve_llm(await db.ai_settings.find_one({"restaurant_id":"r"}))[1] == "new-provider-key"

async def test_runtime_never_borrows_platform_key(monkeypatch):
    from services.ai_service import resolve_llm, generate_reply, FALLBACK
    monkeypatch.setenv("EMERGENT_LLM_KEY","platform-gemini-secret")
    monkeypatch.setenv("TABIAI_API_KEY","platform-tabiai-secret")
    for provider in ("gemini","tabiai"):
        assert resolve_llm({"provider":provider})[1] == ""
        assert resolve_llm({"provider":provider,"api_key":"tenant-secret"})[1] == "tenant-secret"
    assert await generate_reply(restaurant={},ai_settings={},conversation={},customer={},categories=[],items=[],recent_messages=[],incoming_text="hi") == (FALLBACK,None)


async def test_chat_uses_saved_key_and_latest_behavior_without_live_delivery(setup, monkeypatch):
    db,c=setup
    from services import conversation_service as chat, ai_service
    from whatsapp.base import IncomingMessage
    from unittest.mock import AsyncMock
    monkeypatch.setattr(chat,"db",db)
    await db.restaurants.insert_one({"id":"r","name":"Restaurant"})
    await c.put("/api/admin/restaurants/r/ai-settings",json={"api_key":"chat-key"})
    c.headers["Authorization"]="Bearer " + auth.create_access_token("owner","owner@test.local")
    await c.put("/api/restaurant/ai-settings",json={"personality":"Warm","language_behavior":"Urdu","model":"gemini-custom","upsell_enabled":False})
    provider=AsyncMock(return_value=("Test reply",None))
    monkeypatch.setattr(ai_service,"_gemini_reply",provider)
    delivery=AsyncMock()
    monkeypatch.setattr(chat.whatsapp_service,"send_customer_message",delivery)
    message=IncomingMessage(restaurant_id="r",provider="simulator",customer_phone="123",message_id="test",text="hello",timestamp="",customer_name="Test")
    reply=await chat.handle_incoming(message)
    assert reply["text"] == "Test reply"
    kwargs=provider.call_args.kwargs
    assert kwargs["api_key"] == "chat-key"
    assert kwargs["model"] == "gemini-custom"
    assert "Warm" in kwargs["system_prompt"] and "Urdu" in kwargs["system_prompt"]
    assert "Do not suggest extras" in kwargs["system_prompt"]
    delivery.assert_not_awaited()
    await c.put("/api/restaurant/ai-settings",json={"personality":"Concise"})
    await chat.handle_incoming(message)
    assert "Concise" in provider.call_args.kwargs["system_prompt"]
    assert await db.messages.count_documents({"restaurant_id":"r","direction":"out"}) == 2
