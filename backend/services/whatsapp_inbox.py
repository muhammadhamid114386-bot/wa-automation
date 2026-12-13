"""Durable WhatsApp inbox. One API worker preserves message order.
Uncertain attempts require review, never automatic replay of order-changing tools.
"""
import asyncio
import logging
from dataclasses import asdict
from pymongo import ReturnDocument
from tenancy import tenant_db, each_tenant
from database import db, now_iso
from services import conversation_service
from whatsapp.base import IncomingMessage

logger = logging.getLogger(__name__)

async def enqueue(message: IncomingMessage):
    await tenant_db(db, message.restaurant_id).whatsapp_inbox.update_one(
        {"_id": f"{message.provider}:{message.restaurant_id}:{message.message_id}"},
        {"$setOnInsert": {"restaurant_id": message.restaurant_id, "message": asdict(message),
                          "state": "pending", "created_at": now_iso()}}, upsert=True)

async def process_one():
    item = await db.whatsapp_inbox.find_one_and_update(
        {"state": "pending"}, {"$set": {"state": "processing", "started_at": now_iso()}},
        sort=[("created_at", 1)], return_document=ReturnDocument.AFTER)
    if not item:
        return False
    conn = await db.whatsapp_connections.find_one({"restaurant_id": item["restaurant_id"]})
    try:
        if not conn or conn.get("provider") != item["message"]["provider"] or conn.get("enabled") is False:
            state = "review_required"
        else:
            await conversation_service.handle_incoming(IncomingMessage(**item["message"]))
            state = "completed"
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.error("WhatsApp inbox attempt requires review: %s", item["_id"])
        state = "review_required"
    await db.whatsapp_inbox.update_one({"_id": item["_id"]}, {"$set": {"state": state, "finished_at": now_iso()}})
    return True

async def recover_interrupted():
    await db.whatsapp_inbox.update_many({"state": "processing"}, {"$set": {"state": "review_required"}})


async def run():
    await each_tenant(db, recover_interrupted)
    while True:
        try:
            if not await each_tenant(db, process_one):
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("WhatsApp inbox worker temporarily unavailable")
            await asyncio.sleep(5)
