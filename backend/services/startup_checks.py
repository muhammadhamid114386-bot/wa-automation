"""Production startup fails closed without mutating existing business records."""
import os
from urllib.parse import urlparse
from database import db
from tenancy import RoutedDatabase, TENANT_COLLECTIONS, tenant_db

def validate_environment():
    if os.environ.get("APP_ENV") != "production":
        return
    app = os.environ.get("APP_URL", "")
    cors = [v.strip() for v in os.environ.get("CORS_ORIGINS", "").split(",")]
    if urlparse(app).scheme != "https" or not urlparse(app).hostname:
        raise RuntimeError("Production APP_URL must be a public HTTPS origin")
    if not cors or any(not v.startswith("https://") or "*" in v for v in cors):
        raise RuntimeError("Production requires explicit HTTPS CORS origins")
    if len(os.environ.get("JWT_SECRET", "")) < 32:
        raise RuntimeError("Production JWT_SECRET must contain at least 32 characters")
    if os.environ.get("SEED_DEMO", "false").lower() == "true":
        raise RuntimeError("Demo seeding is disabled in production")

async def ensure_indexes():
    # A conflict blocks startup for operator review; never delete conflicting data.
    await db.users.create_index("email", unique=True)
    await db.login_attempts.create_index("identifier", unique=True)
    await db.whatsapp_connections.create_index("restaurant_id", unique=True)
    await db.whatsapp_connections.create_index("meta_phone_number_id", unique=True,
        partialFilterExpression={"meta_phone_number_id": {"$type": "string", "$gt": ""}})
    if isinstance(db, RoutedDatabase):
        legacy = set(await db.control.list_collection_names()) & TENANT_COLLECTIONS
        for name in legacy:
            if await db.control[name].find_one({}, {"_id": 1}):
                raise RuntimeError("Shared data detected. Migrate an offline copy before enabling separate databases.")
        async for row in db.restaurants.find({}, {"id": 1}):
            await tenant_indexes(tenant_db(db, row["id"]))
    else:
        await tenant_indexes(db)


async def tenant_indexes(db):
    await db.customers.create_index([("restaurant_id", 1), ("phone", 1)])
    await db.messages.create_index([("conversation_id", 1), ("created_at", -1)])
    await db.whatsapp_inbox.create_index([("state", 1), ("created_at", 1)])
    await db.counters.create_index("id", unique=True)
    await db.orders.create_index([("restaurant_id", 1), ("created_at", 1)])
    await db.riders.create_index([("restaurant_id", 1), ("name", 1)])
    await db.orders.create_index([("feedback_request.state", 1), ("feedback_request.due_at", 1)])
    await db.orders.create_index("rider_notification.state")
    await db.orders.create_index([("restaurant_id", 1), ("delivered_at", -1)])
