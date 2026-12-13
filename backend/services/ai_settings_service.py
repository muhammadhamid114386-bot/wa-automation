from fastapi import HTTPException
from tenancy import tenant_db
from database import db, NO_ID, new_id, now_iso
from models.ai_settings import AISettingsUpdate


def public_settings(doc):
    defaults = AISettingsUpdate().model_dump(exclude={"api_key", "remove_api_key"})
    result = {key: (doc or {}).get(key, value) for key, value in defaults.items()}
    result["has_api_key"] = bool((doc or {}).get("api_key"))
    result["key_matches_provider"] = not (doc or {}).get("api_key_provider") or (doc or {}).get("api_key_provider") == result["provider"]
    result["api_key_masked"] = "••••••••" if result["has_api_key"] else ""
    return result


def prepare_settings(body, stored=None):
    stored = stored or {}
    updates = body.model_dump(exclude_unset=True, exclude={"api_key", "remove_api_key"})
    key = (getattr(body, "api_key", None) or "").strip()
    if key and getattr(body, "remove_api_key", False):
        raise HTTPException(400, "Choose either a replacement API key or Remove key.")
    if "provider" in updates and stored.get("api_key") and not stored.get("api_key_provider"):
        updates["api_key_provider"] = stored.get("provider", "gemini")
    if getattr(body, "remove_api_key", False):
        updates["api_key"] = ""
    elif key:
        updates["api_key"] = key
        updates["api_key_provider"] = stored.get("provider", "gemini")
    return updates


async def get_settings(restaurant_id):
    if not await db.restaurants.find_one({"id": restaurant_id}, {"id": 1}):
        raise HTTPException(404, "Restaurant not found")
    return await tenant_db(db, restaurant_id).ai_settings.find_one({"restaurant_id": restaurant_id}, NO_ID) or {}


async def save_settings(restaurant_id, body):
    stored = await get_settings(restaurant_id)
    updates = prepare_settings(body, stored)
    defaults = AISettingsUpdate().model_dump(exclude={"api_key", "remove_api_key"})
    await tenant_db(db, restaurant_id).ai_settings.update_one({"restaurant_id": restaurant_id}, {
        "$set": {**updates, "updated_at": now_iso()},
        "$setOnInsert": {"id": new_id(), "restaurant_id": restaurant_id, "created_at": now_iso(), **{k: v for k, v in defaults.items() if k not in updates}},
    }, upsert=True)
    return public_settings(await get_settings(restaurant_id))
