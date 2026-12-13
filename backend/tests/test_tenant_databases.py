import asyncio
import uuid
from unittest.mock import AsyncMock
import httpx
import pytest
from fastapi import FastAPI
import auth
from database import now_iso
from migrate_tenants import migrate
from routers import admin, menu, whatsapp, webhooks, uploads
from services import whatsapp_inbox, startup_checks, ai_settings_service
from tenancy import RoutedDatabase, tenant_db, each_tenant
from tests.test_security_regressions import isolated
from whatsapp.base import ConnectionStatus
from whatsapp import service as providers
from whatsapp.baileys import BaileysProvider


@pytest.fixture
async def platform(isolated, monkeypatch):
    routed = RoutedDatabase(isolated)
    for module in (admin, menu, whatsapp, webhooks, whatsapp_inbox, startup_checks, providers, ai_settings_service, uploads):
        monkeypatch.setattr(module, "db", routed)
    await startup_checks.ensure_indexes()
    await isolated.users.insert_one({"id": "super", "role": "SUPER_ADMIN", "email": "super@example.org"})
    app = FastAPI()
    for router in (admin.router, menu.router, whatsapp.router, webhooks.router, uploads.router):
        app.include_router(router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        try:
            yield routed, client
        finally:
            async for row in isolated.restaurants.find({}):
                await isolated.client.drop_database(tenant_db(routed, row["id"]).name)


def headers(uid, email):
    return {"Authorization": "Bearer " + auth.create_access_token(uid, email)}


async def test_isolation_and_admin_rollup(platform):
    db, client = platform
    with pytest.raises(RuntimeError):
        _ = db.orders
    superuser = headers("super", "super@example.org")
    tenants = []
    for label in ("Pizza", "Burgers"):
        email = label.lower() + "@example.org"
        response = await client.post("/api/admin/restaurants", headers=superuser, json={
            "restaurant_name": label, "owner_name": "Owner", "email": email, "start_date": now_iso()[:10],
            "ai_settings": {"api_key": "fixture-" + label}})
        assert response.status_code == 200, response.text
        rid = response.json()["restaurant"]["id"]
        user = await db.users.find_one_and_update({"restaurant_id": rid}, {"$set": {"must_change_password": False}})
        owner = headers(user["id"], email)
        target = tenant_db(db, rid)
        assert (await target.ai_settings.find_one({}))["api_key"] == "fixture-" + label
        assert (await client.post("/api/menu/categories", headers=owner, json={"name": label})).status_code == 200
        await target.orders.insert_one({"restaurant_id": rid, "id": "same", "total": 15, "created_at": now_iso(), "status": "Delivered"})
        tenants.append((label, owner, target))
    assert tenants[0][2].name != tenants[1][2].name
    async def read(label, owner, target):
        data = (await client.get("/api/menu", headers=owner)).json()
        assert [c["name"] for c in data["categories"]] == [label]
        assert await target.menu_categories.count_documents({}) == 1
    await asyncio.gather(*(read(*row) for row in tenants))
    assert await db.control.menu_categories.count_documents({}) == 0
    summary = (await client.get("/api/admin/summary", headers=superuser)).json()
    assert summary["total_orders"] == 2 and summary["total_revenue"] == 30
    with pytest.raises(RuntimeError):
        _ = db.orders


async def test_baileys_scan_and_deduplication(platform, monkeypatch):
    db, client = platform
    monkeypatch.setenv("WHATSAPP_GATEWAY_SECRET", "test-only")
    monkeypatch.setattr(BaileysProvider, "connect", AsyncMock(return_value=ConnectionStatus(status="connecting", qr_code="fixture")))
    monkeypatch.setattr(BaileysProvider, "get_connection_status", AsyncMock(return_value=ConnectionStatus(status="connected", connected_number="123")))
    handler = AsyncMock()
    monkeypatch.setattr(whatsapp_inbox.conversation_service, "handle_incoming", handler)
    for rid in ("alpha", "beta"):
        await db.restaurants.insert_one({"id": rid})
        await db.users.insert_one({"id": rid, "restaurant_id": rid, "email": rid, "role": "RESTAURANT_ADMIN"})
        owner = headers(rid, rid)
        await client.post("/api/whatsapp/provider", headers=owner, json={"provider": "baileys"})
        result = await client.post("/api/whatsapp/connect", headers=owner)
        assert result.json()["qr_code"] == "fixture"
        assert (await client.get("/api/whatsapp/status", headers=owner)).json()["connected_number"] == "123"
        async def send():
            return await client.post("/api/webhooks/whatsapp/baileys/" + rid, headers={"x-gateway-secret": "test-only"},
                json={"text": "hello", "phone": "123", "messageId": "duplicate"})
        assert (await send()).status_code == (await send()).status_code == 200
        assert await tenant_db(db, rid).whatsapp_inbox.count_documents({}) == 1
    assert await each_tenant(db, whatsapp_inbox.process_one)
    assert {c.args[0].restaurant_id for c in handler.await_args_list} == {"alpha", "beta"}
    assert not await each_tenant(db, whatsapp_inbox.process_one)
    await db.whatsapp_connections.update_one({"restaurant_id": rid}, {"$set": {"enabled": False}})
    assert (await send()).status_code == 409


async def test_migration_keeps_source_and_never_overwrites(isolated):
    target = isolated.client["security_regression_" + uuid.uuid4().hex]
    await isolated.restaurants.insert_one({"id": "one"})
    await isolated.users.insert_one({"role": "SUPER_ADMIN"})
    await isolated.counters.insert_one({"id": "orders:one", "seq": 1017})
    await isolated.orders.insert_one({"restaurant_id": "one", "id": "order"})
    tenant = tenant_db(RoutedDatabase(target), "one")
    try:
        await migrate(isolated, target)
        assert await isolated.orders.count_documents({}) == await tenant.orders.count_documents({}) == 1
        assert await target.orders.count_documents({}) == 0
        assert (await tenant.counters.find_one({}))["seq"] == 1017
        with pytest.raises(RuntimeError):
            await migrate(isolated, target)
    finally:
        await isolated.client.drop_database(target.name)
        await isolated.client.drop_database(tenant.name)
