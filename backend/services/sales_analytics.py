"""Tenant-scoped sales aggregates, calendar-day buckets and comparable periods."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

async def restaurant_clock(db, rid, now=None):
    restaurant = await db.restaurants.find_one({"id": rid}, {"timezone": 1, "currency": 1}) or {}
    name = restaurant.get("timezone") or "Asia/Karachi"
    try:
        zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        name, zone = "Asia/Karachi", ZoneInfo("Asia/Karachi")
    return (now or datetime.now(timezone.utc)).astimezone(zone), name, restaurant.get("currency") or "PKR"

def date_stage():
    return {"$set": {"_created": {"$convert": {"input": "$created_at", "to": "date", "onError": None, "onNull": None}}}}

def money(value):
    return round(float(value or 0), 2)

async def sales_report(db, rid, days=30, scope="all", now=None):
    local_now, tz, currency = await restaurant_clock(db, rid, now)
    start = local_now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days-1)
    previous_start = start - timedelta(days=days)
    # Compare the same number of calendar days, ending at the same local time.
    previous_end = local_now - timedelta(days=days)
    current = {"_created": {"$gte": start, "$lte": local_now}}
    status = {"$in": ["Delivered", "Picked Up"]} if scope == "completed" else {"$ne": "Cancelled"}
    result = await db.orders.aggregate([
        {"$match": {"restaurant_id": rid, "status": status}},
        date_stage(),
        {"$match": {"_created": {"$gte": previous_start, "$lte": local_now}}},
        {"$facet": {
            "daily": [{"$match": current}, {"$group": {
                "_id": {"$dateToString": {"date": "$_created", "format": "%Y-%m-%d", "timezone": tz}},
                "sales": {"$sum": "$total"}, "orders": {"$sum": 1}}}],
            "previous": [{"$match": {"_created": {"$lt": start, "$lte": previous_end}}}, {"$group": {
                "_id": {"$dateToString": {"date": "$_created", "format": "%Y-%m-%d", "timezone": tz}},
                "sales": {"$sum": "$total"}, "orders": {"$sum": 1}}}],
            "mix": [{"$match": current}, {"$group": {"_id": "$order_type", "sales": {"$sum": "$total"}, "orders": {"$sum": 1}}}],
            "items": [{"$match": current}, {"$unwind": "$items"}, {"$group": {
                "_id": {"id": "$items.item_id", "name": "$items.name"},
                "qty": {"$sum": "$items.qty"}, "sales": {"$sum": "$items.line_total"}}},
                {"$sort": {"sales": -1, "_id.name": 1}}, {"$limit": 5}]
        }}
    ]).to_list(1)
    result = result[0] if result else {}
    daily = {d["_id"]: d for d in result.get("daily", [])}
    previous = {d["_id"]: d for d in result.get("previous", [])}
    series = []
    for i in range(days):
        date = (start + timedelta(days=i)).date().isoformat()
        previous_date = (previous_start + timedelta(days=i)).date().isoformat()
        d, p = daily.get(date, {}), previous.get(previous_date, {})
        series.append({"date": date, "previous_date": previous_date, "sales": money(d.get("sales")),
            "orders": d.get("orders", 0), "previous_sales": money(p.get("sales")), "previous_orders": p.get("orders", 0)})
    sales, orders = sum(d["sales"] for d in series), sum(d["orders"] for d in series)
    prev_sales, prev_orders = sum(d["previous_sales"] for d in series), sum(d["previous_orders"] for d in series)
    aov = sales/orders if orders else 0
    prev_aov = prev_sales/prev_orders if prev_orders else 0
    def metric(value, prior):
        return {"value": money(value), "previous": money(prior), "change_pct": round((value-prior)/prior*100, 1) if prior else None}
    return {
        "days": days, "scope": scope, "timezone": tz, "currency": currency,
        "start": start.date().isoformat(), "end": local_now.date().isoformat(),
        "previous_start": previous_start.date().isoformat(), "previous_end": previous_end.date().isoformat(),
        "as_of": local_now.isoformat(),
        "metrics": {"sales": metric(sales, prev_sales), "orders": metric(orders, prev_orders), "aov": metric(aov, prev_aov)},
        "series": series,
        "mix": [{"type": d["_id"] or "other", "sales": money(d["sales"]), "orders": d["orders"]} for d in sorted(result.get("mix", []), key=lambda d: str(d["_id"]))],
        "top_items": [{"id": d["_id"].get("id") or d["_id"]["name"], "name": d["_id"]["name"], "qty": d["qty"], "sales": money(d["sales"])} for d in result.get("items", [])],
    }

async def dashboard_summary(db, rid, now=None):
    local_now, tz, _ = await restaurant_clock(db, rid, now)
    start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    valid = {"status": {"$ne": "Cancelled"}}
    rows = await db.orders.aggregate([
        {"$match": {"restaurant_id": rid}}, date_stage(),
        {"$facet": {
            "all": [{"$count": "count"}],
            "valid": [{"$match": valid}, {"$group": {"_id": None, "sales": {"$sum": "$total"}, "count": {"$sum": 1}}}],
            "today": [{"$match": {**valid, "_created": {"$gte": start, "$lte": local_now}}}, {"$group": {"_id": None, "sales": {"$sum": "$total"}, "count": {"$sum": 1}}}],
            "week": [{"$match": {**valid, "_created": {"$gte": start-timedelta(days=6), "$lte": local_now}}}, {"$group": {"_id": None, "sales": {"$sum": "$total"}}}],
            "month": [{"$match": {**valid, "_created": {"$gte": start-timedelta(days=29), "$lte": local_now}}}, {"$group": {"_id": None, "sales": {"$sum": "$total"}}}],
            "pending": [{"$match": {"status": {"$in": ["New","Confirmed","Preparing","Ready","Out for Delivery"]}}}, {"$count": "count"}],
            "completed": [{"$match": {"status": {"$in": ["Delivered","Picked Up"]}}}, {"$count": "count"}],
            "items": [{"$match": valid}, {"$unwind": "$items"}, {"$group": {"_id": "$items.name", "qty": {"$sum": "$items.qty"}, "revenue": {"$sum": "$items.line_total"}}}, {"$sort": {"qty": -1, "_id": 1}}, {"$limit": 5}]
        }}
    ]).to_list(1)
    data = rows[0]
    def field(key, name):
        return data[key][0].get(name, 0) if data[key] else 0
    return {"today_orders": field("today","count"), "today_sales": money(field("today","sales")),
        "week_sales": money(field("week","sales")), "month_sales": money(field("month","sales")),
        "pending_orders": field("pending","count"), "completed_orders": field("completed","count"),
        "average_order_value": money(field("valid","sales")/field("valid","count")) if field("valid","count") else 0,
        "total_orders": field("all","count"),
        "top_items": [{"name": d["_id"], "qty": d["qty"], "revenue": money(d["revenue"])} for d in data["items"]]}
