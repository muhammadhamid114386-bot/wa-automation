import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient

load_dotenv(Path(__file__).parent / ".env", override=False)

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
from tenancy import RoutedDatabase
control_db = client[os.environ["DB_NAME"]]
db = RoutedDatabase(control_db) if os.getenv("TENANT_DATABASES") == "separate" else control_db

NO_ID = {"_id": 0}


def clean(doc):
    if not doc:
        return doc
    return {k: v for k, v in doc.items() if k != "_id"}


def clean_list(docs):
    return [clean(d) for d in docs]


def new_id() -> str:
    return str(uuid.uuid4())


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def next_order_number(restaurant_id: str) -> int:
    key = f"orders:{restaurant_id}"
    doc = await db.counters.find_one_and_update(
        {"id": key},
        [{"$set": {"id": key, "seq": {"$add": [{"$max": [{"$ifNull": ["$seq", 1000]}, 1000]}, 1]}}}],
        upsert=True,
        return_document=True,
    )
    return doc["seq"]
