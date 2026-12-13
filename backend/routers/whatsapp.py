import os
import httpx
from fastapi import APIRouter, Depends, Request, HTTPException
from pydantic import BaseModel, Field, field_validator
from typing import Literal
from pymongo.errors import DuplicateKeyError
from whatsapp.meta import valid_graph_url

from auth import get_current_restaurant_id
from database import NO_ID, clean, db, now_iso
from whatsapp.service import get_whatsapp_provider

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])


class ProviderBody(BaseModel): provider: Literal["simulator", "meta", "baileys", "evolution"]
class EvolutionConfig(BaseModel):
    evolution_api_url: str | None = None
    evolution_api_key: str | None = None
    evolution_instance_name: str | None = None
class MetaConfig(BaseModel):
    meta_app_id: str | None = None
    meta_app_secret: str | None = None
    meta_graph_api_url: str | None = None
    meta_access_token: str | None = None
    meta_phone_number_id: str | None = None
    meta_waba_id: str | None = None
    meta_verify_token: str | None = None

class SendBody(BaseModel):
    to: str = Field(pattern=r"^\+?[1-9][0-9]{6,14}$")
    text: str = Field(min_length=1, max_length=4096)

    @field_validator("text")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("Message cannot be empty")
        return value.strip()


def _mask(value): return "••••••••" if value else ""
META_SECRETS = {"meta_app_secret", "meta_access_token", "meta_verify_token"}


async def _get_conn(rid):
    await db.whatsapp_connections.update_one({"restaurant_id": rid}, {"$setOnInsert":
        {"id": rid, "restaurant_id": rid, "provider": "simulator", "status": "connected", "logs": []}}, upsert=True)
    return await db.whatsapp_connections.find_one({"restaurant_id": rid}, NO_ID)



def _public(conn, base_url=None):
    conn = clean(conn) or {}; app_url = (base_url or os.environ.get("APP_URL", "")).rstrip("/")
    return {"provider": conn.get("provider", "simulator"), "status": conn.get("status", "disconnected"), "connected_number": conn.get("connected_number"), "last_connected_at": conn.get("last_connected_at"), "logs": conn.get("logs", [])[-15:], "evolution": {"evolution_api_url": conn.get("evolution_api_url", ""), "evolution_api_key_masked": _mask(conn.get("evolution_api_key", "")), "evolution_instance_name": conn.get("evolution_instance_name", ""), "configured": bool(conn.get("evolution_api_url") or os.environ.get("EVOLUTION_API_URL"))}, "meta": {"meta_app_id": conn.get("meta_app_id", ""), "meta_app_secret_masked": _mask(conn.get("meta_app_secret", "")), "meta_graph_api_url": conn.get("meta_graph_api_url", "https://graph.facebook.com/v21.0"), "meta_phone_number_id": conn.get("meta_phone_number_id", ""), "meta_waba_id": conn.get("meta_waba_id", ""), "meta_access_token_masked": _mask(conn.get("meta_access_token", "")), "meta_verify_token_masked": _mask(conn.get("meta_verify_token", "")), "webhook_url": f"{app_url}/api/webhooks/whatsapp/meta", "configured": bool(conn.get("meta_access_token") and conn.get("meta_phone_number_id"))}, "evolution_webhook_url": f"{app_url}/api/webhooks/whatsapp/evolution/{conn.get('restaurant_id')}"}


@router.get("/config")
async def get_config(request: Request, rid: str = Depends(get_current_restaurant_id)):
    result = _public(await _get_conn(rid))
    result["diagnostics"] = {
        "last_webhook_at": (await _get_conn(rid)).get("last_webhook_at"),
        "pending": await db.whatsapp_inbox.count_documents({"restaurant_id": rid, "state": "pending"}),
        "review_required": await db.whatsapp_inbox.count_documents({"restaurant_id": rid, "state": "review_required"}),
        "failed_sends": await db.whatsapp_outbound.count_documents({"restaurant_id": rid, "status": "failed"}),
    }
    return result


@router.post("/provider")
async def set_provider(body: ProviderBody, rid: str = Depends(get_current_restaurant_id)):
    if body.provider == "evolution" and os.environ.get("APP_ENV") == "production":
        raise HTTPException(400, "Evolution is disabled on this deployment")
    await _get_conn(rid)
    await db.whatsapp_connections.update_one({"restaurant_id": rid}, {"$set": {"provider": body.provider, "enabled": body.provider == "simulator", "status": "connected" if body.provider == "simulator" else "disconnected"}, "$push": {"logs": f"{now_iso()} — provider switched to {body.provider}"}})
    return _public(await _get_conn(rid))


@router.put("/evolution")
async def set_evolution(body: EvolutionConfig, rid: str = Depends(get_current_restaurant_id)):
    await db.whatsapp_connections.update_one({"restaurant_id": rid}, {"$set": {k: v for k, v in body.model_dump().items() if v is not None}})
    return _public(await _get_conn(rid))


@router.put("/meta")
async def set_meta(body: MetaConfig, rid: str = Depends(get_current_restaurant_id)):
    await _get_conn(rid)
    if body.meta_graph_api_url and not valid_graph_url(body.meta_graph_api_url):
        raise HTTPException(422, "Use the official https://graph.facebook.com/vXX.0 endpoint")
    for value in (body.meta_phone_number_id, body.meta_waba_id, body.meta_app_id):
        if value and (not value.isascii() or not value.isdigit()):
            raise HTTPException(422, "Meta identifiers must contain digits only")
    updates = {k: v for k, v in body.model_dump().items() if v is not None and (k not in META_SECRETS or v.strip())}
    if updates:
        try:
            await db.whatsapp_connections.update_one({"restaurant_id": rid}, {"$set": {**updates, "status": "disconnected", "enabled": False}})
        except DuplicateKeyError:
            raise HTTPException(409, "This Meta phone number is already assigned to another restaurant")
    return _public(await _get_conn(rid))


@router.post("/connect")
async def connect(rid: str = Depends(get_current_restaurant_id)):
    provider = await get_whatsapp_provider(rid)
    status = await provider.connect()
    await db.whatsapp_connections.update_one({"restaurant_id": rid, "provider": provider.name}, {"$set": {"status": status.status, "enabled": status.status == "connected" or (provider.name == "baileys" and status.status == "connecting"), "connected_number": status.connected_number, "last_connected_at": status.last_connected_at}, "$push": {"logs": {"$each": status.logs or []}}})
    result = _public(await _get_conn(rid)); result.update({"qr_code": status.qr_code, "detail": status.detail}); return result


@router.post("/disconnect")
async def disconnect(rid: str = Depends(get_current_restaurant_id)):
    status = await (await get_whatsapp_provider(rid)).disconnect()
    await db.whatsapp_connections.update_one({"restaurant_id": rid}, {"$set": {"status": status.status, "enabled": False, "connected_number": None}})
    return _public(await _get_conn(rid))


@router.get("/gateway-health")
async def gateway_health(rid: str = Depends(get_current_restaurant_id)):
    url = (os.environ.get("WHATSAPP_GATEWAY_URL") or "http://localhost:3001").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            resp = await http.get(f"{url}/health")
            ok = resp.status_code == 200 and resp.json().get("ok") is True
    except Exception:
        ok = False
    return {"ok": ok, "checked_at": now_iso()}


@router.get("/status")
async def status(rid: str = Depends(get_current_restaurant_id)):
    provider = await get_whatsapp_provider(rid)
    st = await provider.get_connection_status()
    updates = {"status": st.status}
    if provider.name == "baileys":
        updates["connected_number"] = st.connected_number
        if st.status == "connected":
            updates["last_connected_at"] = st.last_connected_at
    await db.whatsapp_connections.update_one({"restaurant_id": rid, "provider": provider.name}, {"$set": updates})
    result = _public(await _get_conn(rid)); result.update({"detail": st.detail, "qr_code": st.qr_code}); return result


@router.post("/send")
async def send_message(body: SendBody, rid: str = Depends(get_current_restaurant_id)):
    provider = await get_whatsapp_provider(rid)
    sent = await provider.send_message(body.to.strip(), body.text.strip())
    if not sent:
        raise HTTPException(status_code=409, detail="Message was not accepted. Check connection, Meta permissions and the customer service window.")
    return {"ok": True}