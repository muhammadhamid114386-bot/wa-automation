import hashlib
import hmac
import json
import os
from fastapi import APIRouter, HTTPException, Request, Response
from tenancy import tenant_db, restaurant_scope
from database import NO_ID, db, now_iso
from services import conversation_service, whatsapp_inbox
from whatsapp.base import IncomingMessage

router = APIRouter(prefix="/webhooks/whatsapp", tags=["webhooks"])

@router.get("/meta")
async def meta_verify(request: Request):
    params = request.query_params
    token = params.get("hub.verify_token")
    if not token or params.get("hub.mode") != "subscribe" or not params.get("hub.challenge"):
        raise HTTPException(403, "Verification failed")
    conn = await db.whatsapp_connections.find_one({"provider": "meta", "meta_verify_token": token}, NO_ID)
    if not conn:
        raise HTTPException(403, "Verification failed")
    return Response(content=params["hub.challenge"], media_type="text/plain")

@router.post("/meta")
async def meta_webhook(request: Request):
    raw = await request.body()
    if len(raw) > 1024 * 1024:
        raise HTTPException(413, "Webhook too large")
    try:
        body = json.loads(raw)
        if not isinstance(body, dict) or body.get("object") != "whatsapp_business_account":
            raise ValueError()
        changes = [change for entry in body.get("entry", []) for change in entry.get("changes", [])]
        if any(not isinstance(c, dict) or not isinstance(c.get("value"), dict) for c in changes):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid webhook")
    signature = request.headers.get("x-hub-signature-256", "")
    verified = []
    # Authenticate the complete batch before any writes.
    for change in changes:
        value = change["value"]
        phone_id = (value.get("metadata") or {}).get("phone_number_id")
        if not phone_id:
            raise HTTPException(400, "Missing phone number identifier")
        conn = await db.whatsapp_connections.find_one({"provider": "meta", "meta_phone_number_id": phone_id}, NO_ID)
        secret = (conn or {}).get("meta_app_secret", "")
        expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(expected, signature):
            raise HTTPException(401, "Invalid webhook signature")
        verified.append((conn, value))
    if not verified:
        raise HTTPException(400, "Empty webhook")
    for conn, value in verified:
        await db.whatsapp_connections.update_one({"restaurant_id": conn["restaurant_id"]}, {"$set": {"last_webhook_at": now_iso()}})
        for status in value.get("statuses", []):
            if status.get("id") and status.get("status") in {"sent", "delivered", "read", "failed"}:
                await tenant_db(db, conn["restaurant_id"]).whatsapp_delivery_events.update_one(
                    {"_id": f"{conn['restaurant_id']}:{status['id']}:{status['status']}"},
                    {"$setOnInsert": {"restaurant_id": conn["restaurant_id"], "provider_message_id": status["id"],
                        "status": status["status"], "timestamp": status.get("timestamp"), "received_at": now_iso(),
                        "error_codes": [e.get("code") for e in status.get("errors", [])]}}, upsert=True)
        contacts = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts", [])}
        for message in value.get("messages", []):
            text = (message.get("text") or {}).get("body", "")
            if message.get("type") == "text" and message.get("id") and message.get("from") and text:
                await whatsapp_inbox.enqueue(IncomingMessage(
                    restaurant_id=conn["restaurant_id"], provider="meta", customer_phone=message["from"],
                    message_id=message["id"], text=text, timestamp=now_iso(), customer_name=contacts.get(message["from"])))
    return {"ok": True}

def require_secret(request, environment, header):
    secret = os.environ.get(environment, "")
    if not secret or not hmac.compare_digest(secret, request.headers.get(header, "")):
        raise HTTPException(401, "Unauthorized webhook")

@router.post("/evolution/{restaurant_id}")
async def evolution_webhook(restaurant_id: str, request: Request):
    require_secret(request, "EVOLUTION_WEBHOOK_SECRET", "x-webhook-secret")
    body = await request.json(); data = body.get("data", {}); key = data.get("key", {}); text = (data.get("message", {}) or {}).get("conversation", "")
    if not key.get("fromMe") and key.get("remoteJid") and text:
        with restaurant_scope(restaurant_id):
            await conversation_service.handle_incoming(IncomingMessage(restaurant_id=restaurant_id, provider="evolution", customer_phone=key["remoteJid"].split("@")[0], message_id=key.get("id", ""), text=text, timestamp=now_iso()))
    return {"ok": True}

@router.post("/baileys/{restaurant_id}")
async def baileys_webhook(restaurant_id: str, request: Request):
    require_secret(request, "WHATSAPP_GATEWAY_SECRET", "x-gateway-secret")
    body = await request.json(); phone = (body.get("phone") or "").strip(); text = (body.get("text") or "").strip()
    conn = await db.whatsapp_connections.find_one({"restaurant_id": restaurant_id, "provider": "baileys", "enabled": True})
    if not conn:
        raise HTTPException(409, "Baileys is inactive for this restaurant")
    if phone and text and body.get("messageId"):
        await whatsapp_inbox.enqueue(IncomingMessage(restaurant_id=restaurant_id, provider="baileys", customer_phone=phone, message_id=body.get("messageId", ""), text=text, timestamp=body.get("timestamp") or now_iso(), customer_name=body.get("pushName")))
    return {"ok": True}
