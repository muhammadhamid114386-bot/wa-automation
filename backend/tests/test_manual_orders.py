import asyncio
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
import database
from models.manual_order import ManualOrderBody
from services import manual_order_service as service, notification_service, sales_analytics
from routers import orders as routes
from tests.test_security_regressions import isolated

@pytest.fixture
async def setup(isolated, monkeypatch):
    for module in (service, database, routes, notification_service):
        monkeypatch.setattr(module, "db", isolated)
    await isolated.counters.create_index("id", unique=True)
    await isolated.restaurants.insert_one({"id": "r", "name": "Test", "currency": "PKR", "min_order": 0, "delivery_fee": 50})
    await isolated.menu_items.insert_many([
        {"id": "burger", "restaurant_id": "r", "name": "Burger", "price": 100, "available": True, "addons": [{"name": "Cheese", "price": 20}]},
        {"id": "pizza", "restaurant_id": "r", "name": "Pizza", "price": 200, "available": True, "variants": [{"name": "Large", "price": 300}]},
        {"id": "foreign", "restaurant_id": "other", "name": "Other", "price": 1, "available": True}])
    return isolated

def body(**changes):
    return ManualOrderBody(**{"request_id": str(uuid4()), "customer_name": "Walk-in", "order_type": "pickup",
        "items": [{"item_id": "burger", "qty": 2}], **changes})

async def create(db, **changes):
    request = body(**changes)
    quote = await service.prepare("r", request)
    request.expected_total = quote["total"]
    return await service.create("r", "staff", request), request

async def test_walkin_creation_and_sales(setup):
    order, request = await create(setup, notes="No onions")
    assert order["source"] == "manual" and order["status"] == "New" and order["created_by"] == "staff"
    assert order["total"] == 200 and order["notes"] == "No onions" and order["customer_phone"] == ""
    customer = await setup.customers.find_one({"id": order["customer_id"]})
    assert customer["total_orders"] == 1 and customer["total_spent"] == 200
    report = await sales_analytics.sales_report(setup, "r", 7)
    assert report["metrics"]["sales"]["value"] == 200

async def test_delivery_variants_addons_and_server_total(setup):
    order, _ = await create(setup, order_type="delivery", customer_phone="+92 300 1234567", address="House 1 Main Road",
        items=[{"item_id": "pizza", "qty": 1, "variant": "Large"}, {"item_id": "burger", "qty": 2, "addons": ["Cheese"]}])
    assert order["total"] == 590 and order["delivery_fee"] == 50
    assert order["customer_phone"] == "923001234567"
    assert order["items"][0]["name"] == "Pizza (Large)"

@pytest.mark.parametrize("changes", [
    {"items": [{"item_id": "foreign", "qty": 1}]},
    {"items": [{"item_id": "pizza", "qty": 1}]},
    {"items": [{"item_id": "burger", "qty": 1, "addons": ["Unknown"]}]},
    {"items": [{"item_id": "burger", "qty": 1, "addons": ["Cheese", "Cheese"]}]},
    {"order_type": "delivery", "address": "x"},
    {"customer_phone": "not-a-phone"},
    {"customer_name": "   "},
    {"items": [{"item_id": "burger", "qty": 1, "existing_line": 0}]},
])
async def test_invalid_or_cross_tenant_inputs(setup, changes):
    with pytest.raises(HTTPException):
        await service.prepare("r", body(**changes))
    assert await setup.orders.count_documents({}) == 0

@pytest.mark.parametrize("qty", [0, -1, 100, 1.5, True])
def test_quantity_validation(qty):
    with pytest.raises(ValidationError):
        body(items=[{"item_id": "burger", "qty": qty}])

async def test_duplicate_create_is_atomic_and_recoverable(setup, monkeypatch):
    request = body(expected_total=200, customer_phone="923001234567")
    orders = await asyncio.gather(*(service.create("r", "staff", request) for _ in range(10)))
    assert len({o["id"] for o in orders}) == 1
    assert await setup.orders.count_documents({}) == 1
    customer = await setup.customers.find_one({})
    assert customer["total_orders"] == 1 and customer["total_spent"] == 200
    changed = request.model_copy(update={"notes": "Different request"})
    with pytest.raises(HTTPException) as e: await service.create("r", "staff", changed)
    assert e.value.status_code == 409

async def test_price_changes_require_new_review(setup):
    request = body(expected_total=200)
    await setup.menu_items.update_one({"id": "burger"}, {"$set": {"price": 150}})
    with pytest.raises(HTTPException) as e: await service.create("r", "staff", request)
    assert e.value.status_code == 409
    assert await setup.orders.count_documents({}) == 0

async def test_staff_edit_preserves_old_price_and_records_history(setup):
    order, _ = await create(setup)
    await setup.menu_items.update_one({"id": "burger"}, {"$set": {"price": 999}})
    request = body(items=[{"item_id": "burger", "qty": 3, "existing_line": 0}], reason="Added one at customer request", notes="Extra napkins")
    request.expected_total = (await service.prepare("r", request, order))["total"]
    saved = await service.edit("r", "staff", order["id"], request)
    assert saved["total"] == 300 and saved["revision"] == 1
    assert saved["amendments"][0]["actor"] == "staff" and saved["amendments"][0]["before_total"] == 200
    await service.edit("r", "staff", order["id"], request)
    assert (await setup.customers.find_one({}))["total_spent"] == 300
    assert len((await setup.orders.find_one({}))["amendments"]) == 1
    with pytest.raises(HTTPException):
        await service.edit("other", "staff", order["id"], request)

async def test_stale_edit_and_post_dispatch_edit_blocked(setup):
    order, _ = await create(setup)
    request = body(reason="Update", expected_total=200)
    await setup.orders.update_one({"id": order["id"]}, {"$set": {"revision": 1}})
    with pytest.raises(HTTPException) as e: await service.edit("r", "staff", order["id"], request)
    assert e.value.status_code == 409
    await setup.orders.update_one({"id": order["id"]}, {"$set": {"revision": 0, "status": "Out for Delivery"}})
    with pytest.raises(HTTPException): await service.edit("r", "staff", order["id"], request)

async def test_cancel_updates_totals_and_manual_never_notifies(setup, monkeypatch):
    sender = AsyncMock()
    monkeypatch.setattr(notification_service.whatsapp_service, "send_order_notification", sender)
    order, _ = await create(setup, customer_phone="923001234567")
    await routes.update_status(order["id"], routes.StatusBody(status="Confirmed"), "r")
    sender.assert_not_called()
    await routes.update_status(order["id"], routes.StatusBody(status="Cancelled"), "r")
    assert (await setup.customers.find_one({}))["total_spent"] == 0
    assert (await sales_analytics.sales_report(setup, "r", 7))["metrics"]["sales"]["value"] == 0
    with pytest.raises(HTTPException): await routes.update_status(order["id"], routes.StatusBody(status="New"), "r")

async def test_delivery_area_minimum_and_availability(setup):
    await setup.restaurants.update_one({"id": "r"}, {"$set": {"delivery_mode": "zones", "restrict_to_zones": True,
        "delivery_zones": [{"id": "z", "name": "DHA", "aliases": [], "fee": 75, "min_order": 250}]}})
    request = body(order_type="delivery", customer_phone="923001234567", address="House 1 Gulberg")
    with pytest.raises(HTTPException): await service.prepare("r", request)
    request.address = "House 1 DHA"
    with pytest.raises(HTTPException): await service.prepare("r", request)
    request.items[0].qty = 3
    assert (await service.prepare("r", request))["total"] == 375
    await setup.menu_items.update_one({"id": "burger"}, {"$set": {"available": False}})
    with pytest.raises(HTTPException): await service.prepare("r", request)

async def test_api_preview_create_edit_and_forbidden_price(setup):
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_current_restaurant_id] = lambda: "r"
    app.dependency_overrides[routes.get_current_user] = lambda: {"id": "staff"}
    payload = body().model_dump(mode="json")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        preview = await c.post("/orders/manual/preview", json=payload)
        assert preview.status_code == 200
        payload["expected_total"] = preview.json()["total"]
        saved = await c.post("/orders/manual", json=payload)
        assert saved.status_code == 200
        payload["items"][0]["unit_price"] = 1
        assert (await c.post("/orders/manual", json=payload)).status_code == 422

async def test_replay_repairs_customer_update_after_failure(setup, monkeypatch):
    real_sync = service.sync_customer
    monkeypatch.setattr(service, "sync_customer", AsyncMock(side_effect=RuntimeError("interrupted")))
    request = body(expected_total=200)
    with pytest.raises(RuntimeError): await service.create("r", "staff", request)
    monkeypatch.setattr(service, "sync_customer", real_sync)
    await service.create("r", "staff", request)
    assert await setup.orders.count_documents({}) == 1
    assert (await setup.customers.find_one({}))["total_spent"] == 200


async def test_edit_namespace_does_not_collide_with_create_request(setup):
    order, request = await create(setup)
    request.items[0].qty = 3
    request.reason = "Add one"
    request.expected_total = 300
    saved = await service.edit("r", "staff", order["id"], request)
    assert saved["total"] == 300
    assert (await setup.customers.find_one({}))["total_spent"] == 300
    request.notes = "Changed after saved"
    with pytest.raises(HTTPException) as e:
        await service.edit("r", "staff", order["id"], request)
    assert e.value.status_code == 409
