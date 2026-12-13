from datetime import datetime, timezone
import httpx
import pytest
from fastapi import FastAPI
from services.sales_analytics import sales_report, dashboard_summary
from routers import analytics
from tests.test_security_regressions import isolated

NOW = datetime(2026, 9, 21, 10, 0, tzinfo=timezone.utc)

async def order(db, **changes):
    row = {"restaurant_id": "r", "created_at": "2026-09-21T08:00:00+00:00", "status": "New",
        "order_type": "delivery", "total": 250.5,
        "items": [{"item_id": "burger", "name": "Burger", "qty": 2, "line_total": 200.5}], **changes}
    await db.orders.insert_one(row)

async def test_zero_days_and_no_fake_growth(isolated):
    report = await sales_report(isolated, "r", 7, now=NOW)
    assert len(report["series"]) == 7
    assert report["series"][0]["date"] == "2026-09-15"
    assert report["metrics"]["sales"] == {"value": 0, "previous": 0, "change_pct": None}
    assert report["mix"] == [] and report["top_items"] == []

async def test_tenant_cancellations_completed_filter_and_item_fees(isolated):
    await order(isolated)
    await order(isolated, total=100, order_type="pickup", status="Picked Up")
    await order(isolated, total=9999, status="Cancelled")
    await order(isolated, restaurant_id="other", total=9999)
    report = await sales_report(isolated, "r", 7, now=NOW)
    assert report["metrics"]["sales"]["value"] == 350.5
    assert report["metrics"]["orders"]["value"] == 2
    assert report["metrics"]["aov"]["value"] == 175.25
    assert report["top_items"][0]["sales"] == 401
    assert {m["type"] for m in report["mix"]} == {"delivery", "pickup"}
    completed = await sales_report(isolated, "r", 7, "completed", now=NOW)
    assert completed["metrics"]["sales"]["value"] == 100
    assert completed["metrics"]["orders"]["value"] == 1

async def test_timezone_and_partial_period_comparison(isolated):
    # Sep 21 Pakistan begins at Sep 20 19:00 UTC.
    await order(isolated, created_at="2026-09-20T19:00:00Z", total=200)
    await order(isolated, created_at="2026-09-20T18:59:59Z", total=50)
    await order(isolated, created_at="2026-09-14T09:00:00Z", total=100)
    await order(isolated, created_at="2026-09-14T11:00:00Z", total=900) # after comparable cutoff
    await order(isolated, created_at="not-a-date", total=900)
    await order(isolated, created_at="2026-09-22T09:00:00Z", total=900)
    report = await sales_report(isolated, "r", 7, now=NOW)
    assert report["series"][-1]["sales"] == 200
    assert report["metrics"]["sales"] == {"value": 250, "previous": 100, "change_pct": 150}
    summary = await dashboard_summary(isolated, "r", now=NOW)
    assert summary["today_sales"] == 200

async def test_unlimited_orders_and_updated_totals(isolated):
    await isolated.orders.insert_many([{"restaurant_id": "r", "status": "Delivered", "order_type": "delivery",
        "created_at": "2026-09-21T08:00:00Z", "total": 1, "items": []} for _ in range(2100)])
    report = await sales_report(isolated, "r", 30, now=NOW)
    assert report["metrics"]["orders"]["value"] == 2100
    assert report["metrics"]["sales"]["value"] == 2100
    summary = await dashboard_summary(isolated, "r", now=NOW)
    assert summary["total_orders"] == 2100 and summary["today_sales"] == 2100
    await isolated.orders.update_one({"restaurant_id": "r"}, {"$set": {"total": 20}})
    assert (await sales_report(isolated, "r", 30, now=NOW))["metrics"]["sales"]["value"] == 2119

async def test_api_parameters_and_scope(isolated, monkeypatch):
    monkeypatch.setattr(analytics, "db", isolated)
    app = FastAPI()
    app.include_router(analytics.router)
    app.dependency_overrides[analytics.get_current_restaurant_id] = lambda: "r"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for days in (7, 30, 90):
            response = await client.get(f"/analytics/sales?days={days}&scope=completed")
            assert response.status_code == 200
            assert len(response.json()["series"]) == days
        for query in ("days=365", "scope=other", "days=-1"):
            assert (await client.get("/analytics/sales?" + query)).status_code == 422

async def test_timezone_configuration_and_fallback(isolated):
    await isolated.restaurants.insert_one({"id": "r", "timezone": "America/New_York", "currency": "USD"})
    report = await sales_report(isolated, "r", 7, now=NOW)
    assert report["timezone"] == "America/New_York" and report["currency"] == "USD"
    await isolated.restaurants.update_one({"id": "r"}, {"$set": {"timezone": "invalid"}})
    assert (await sales_report(isolated, "r", 7, now=NOW))["timezone"] == "Asia/Karachi"
