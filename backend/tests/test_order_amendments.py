import asyncio
from copy import deepcopy
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from database import now_iso, new_id
from services import order_amendment_service as amendments, ai_service
from routers import orders as routes, analytics
from tests.test_security_regressions import isolated

@pytest.fixture
async def setup(isolated,monkeypatch):
    for module in (amendments,ai_service,routes,analytics): monkeypatch.setattr(module,"db",isolated)
    monkeypatch.setattr(routes.notification_service,"notify_status_change",AsyncMock())
    restaurant={"id":"r","name":"Test","min_order":0,"currency":"PKR"}
    customer={"id":"c","restaurant_id":"r","total_spent":250}
    order={"id":"o","restaurant_id":"r","customer_id":"c","conversation_id":"chat","order_number":1001,"status":"New","status_history":[{"status":"New","at":now_iso()}],"order_type":"delivery","items":[{"item_id":"burger","name":"Burger","qty":2,"unit_price":100,"line_total":200}],"subtotal":200,"delivery_fee":50,"total":250,"currency":"PKR","created_at":now_iso()}
    await isolated.orders.insert_one(deepcopy(order)); await isolated.customers.insert_one(deepcopy(customer))
    await isolated.conversations.insert_one({"id":"chat","restaurant_id":"r","customer_id":"c","cart":[]})
    await isolated.menu_items.insert_one({"id":"drink","restaurant_id":"r","name":"Drink","price":30,"available":True})
    await incoming(isolated)
    return isolated,restaurant,customer,order

async def incoming(db):
    await db.messages.insert_one({"id":new_id(),"conversation_id":"chat","direction":"in","text":"yes","created_at":now_iso()})

async def propose(setup,**changes):
    db,r,c,o=setup
    return await amendments.preview(r,c,"chat",{"order_number":1001,**changes})

@pytest.mark.parametrize("status",["New","Confirmed","Preparing","Ready"])
async def test_add_allowed_before_dispatch(setup,status):
    db,r,c,o=setup
    await db.orders.update_one({"id":"o"},{"$set":{"status":status}})
    p=await propose(setup,changes=[{"action":"add","item_name":"Drink","quantity":2}])
    assert p["new_total"]==310
    await incoming(db)
    q=await amendments.confirm(r,c,"chat",p["proposal_id"])
    assert q["total"]==310
    assert (await db.customers.find_one({"id":"c"}))["total_spent"]==310
    assert (await analytics.summary("r"))["today_sales"]==310

@pytest.mark.parametrize("status",["Confirmed","Preparing","Ready","Out for Delivery","Delivered","Picked Up","Cancelled"])
@pytest.mark.parametrize("operation",["cancel","edit"])
async def test_restrict_cancel_and_edit_after_confirmation(setup,status,operation):
    db,r,c,o=setup
    await db.orders.update_one({"id":"o"},{"$set":{"status":status}})
    with pytest.raises(amendments.AmendmentError):
        await propose(setup,**({"cancel":True} if operation=="cancel" else {"changes":[{"action":"set_quantity","line":1,"quantity":1}]}))

@pytest.mark.parametrize("status",["Out for Delivery","Delivered","Picked Up","Cancelled"])
async def test_no_additions_when_dispatched_or_closed(setup,status):
    db,r,c,o=setup
    await db.orders.update_one({"id":"o"},{"$set":{"status":status}})
    with pytest.raises(amendments.AmendmentError): await propose(setup,changes=[{"action":"add","item_name":"Drink"}])

async def test_cancel_confirmation_replay_and_dashboard(setup):
    db,r,c,o=setup
    queue=await amendments.bus.subscribe("r")
    try:
        p=await propose(setup,cancel=True)
        with pytest.raises(amendments.AmendmentError): await amendments.confirm(r,c,"chat",p["proposal_id"])
        await incoming(db)
        results=await asyncio.gather(*(amendments.confirm(r,c,"chat",p["proposal_id"]) for _ in range(2)),return_exceptions=True)
        assert any(isinstance(x,dict) and x.get("cancelled") for x in results)
        assert (await amendments.confirm(r,c,"chat",p["proposal_id"]))["already_applied"]
        assert (await db.customers.find_one({"id":"c"}))["total_spent"]==0
        assert len((await db.orders.find_one({"id":"o"}))["amendments"])==1
        summary=await analytics.summary("r")
        assert summary["today_sales"]==0 and summary["pending_orders"]==0 and summary["top_items"]==[]
        assert 'order_update' in await asyncio.wait_for(queue.get(),1)
    finally: amendments.bus.unsubscribe("r",queue)

async def test_staff_confirmation_invalidates_preview(setup):
    db,r,c,o=setup
    p=await propose(setup,cancel=True)
    await routes.update_status("o",routes.StatusBody(status="Confirmed"),"r")
    await incoming(db)
    with pytest.raises(amendments.AmendmentError): await amendments.confirm(r,c,"chat",p["proposal_id"])
    with pytest.raises(HTTPException): await routes.update_status("o",routes.StatusBody(status="New"),"r")
    assert (await db.orders.find_one({"id":"o"}))["status"]=="Confirmed"

async def test_scope_and_ai_tools(setup):
    db,r,c,o=setup
    with pytest.raises(amendments.AmendmentError): await amendments.preview(r,{"id":"stranger"},"chat",{"order_number":1001,"cancel":True})
    assert (await ai_service._dispatch("get_order_status",{"order_number":1001},r,[],"chat",{"id":"stranger"})).get("error")
    p=await ai_service._dispatch("preview_order_change",{"order_number":1001,"changes":[{"action":"set_quantity","line":1,"quantity":1}]},r,[],"chat",c)
    assert p["new_total"]==150
    await incoming(db)
    denied=await ai_service._dispatch("confirm_order_change",{"proposal_id":p["proposal_id"],"confirmed":False},r,[],"chat",c)
    assert denied.get("error")
    q=await ai_service._dispatch("confirm_order_change",{"proposal_id":p["proposal_id"],"confirmed":True},r,[],"chat",c)
    assert q["total"]==150

async def test_invalid_quantity_and_changed_price(setup):
    db,r,c,o=setup
    for quantity in (0,-1,1.5,True,100):
        with pytest.raises(amendments.AmendmentError): await propose(setup,changes=[{"action":"add","item_name":"Drink","quantity":quantity}])
    p=await propose(setup,changes=[{"action":"add","item_name":"Drink"}])
    await db.menu_items.update_one({"id":"drink"},{"$set":{"price":45}})
    await incoming(db)
    with pytest.raises(amendments.AmendmentError): await amendments.confirm(r,c,"chat",p["proposal_id"])
    assert (await db.orders.find_one({"id":"o"}))["total"]==250


async def test_variants_address_and_removal(setup):
    db,r,c,o=setup
    r.update(delivery_mode="zones",restrict_to_zones=True,delivery_zones=[{"id":"z","name":"DHA","active":True,"fee":70}])
    await db.menu_items.update_one({"id":"drink"},{"$set":{"variants":[{"name":"Large","price":50}],"addons":[{"name":"Ice","price":5}]}})
    p=await propose((db,r,c,o),changes=[{"action":"remove","line":1},{"action":"add","item_name":"Drink","quantity":2,"variant":"Large","addons":["Ice"]}],address="12 Main Street DHA")
    assert p["new_total"]==180
    await incoming(db)
    q=await amendments.confirm(r,c,"chat",p["proposal_id"])
    assert q["items"][0]["name"]=="Drink (Large) + Ice"
    assert (await db.orders.find_one({"id":"o"}))["delivery_fee"]==70

async def test_history_and_expiry_enforced(setup):
    db,r,c,o=setup
    p=await propose(setup,cancel=True)
    await db.conversations.update_one({"id":"chat"},{"$set":{"pending_order_change.expires_at":"2000-01-01T00:00:00+00:00"}})
    await incoming(db)
    with pytest.raises(amendments.AmendmentError): await amendments.confirm(r,c,"chat",p["proposal_id"])
    await db.orders.update_one({"id":"o"},{"$push":{"status_history":{"status":"Confirmed","at":now_iso()}}})
    with pytest.raises(amendments.AmendmentError): await propose(setup,cancel=True)
