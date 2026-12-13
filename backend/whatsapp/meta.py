import re
import httpx
from database import db, now_iso
from .base import ConnectionStatus, WhatsAppProvider

DEFAULT_GRAPH_URL = "https://graph.facebook.com/v21.0"

def valid_graph_url(value):
    return bool(re.fullmatch(r"https://graph\.facebook\.com/v[0-9]+\.0/?", value))

class MetaCloudProvider(WhatsAppProvider):
    name = "meta"

    @property
    def graph_url(self):
        value = (self.config.get("meta_graph_api_url") or DEFAULT_GRAPH_URL).rstrip("/")
        if not valid_graph_url(value):
            raise ValueError("Only the official Meta Graph API URL is allowed")
        return value

    @property
    def access_token(self):
        return self.config.get("meta_access_token") or ""

    @property
    def phone_number_id(self):
        return self.config.get("meta_phone_number_id") or ""

    def _configured(self):
        return bool(self.access_token and re.fullmatch(r"[0-9]+", self.phone_number_id))

    async def connect(self):
        return await self._verify()

    async def disconnect(self):
        return ConnectionStatus(status="disconnected", detail="Messaging paused; credentials retained")

    async def send_message(self, to_phone, text):
        if not self._configured() or self.config.get("enabled") is False:
            return False
        accepted = False
        code = None
        provider_id = None
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(f"{self.graph_url}/{self.phone_number_id}/messages",
                    headers={"Authorization": f"Bearer {self.access_token}"},
                    json={"messaging_product": "whatsapp", "to": to_phone, "type": "text", "text": {"body": text}})
                payload = response.json()
                accepted = response.is_success and bool(payload.get("messages"))
                provider_id = payload["messages"][0].get("id") if accepted else None
                code = (payload.get("error") or {}).get("code")
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass
        # An acceptance is not a delivery receipt. Never store tokens or provider error bodies.
        await db.whatsapp_outbound.insert_one({"restaurant_id": self.restaurant_id,
            "to": to_phone, "provider_message_id": provider_id,
            "status": "accepted" if accepted else "failed", "error_code": code, "created_at": now_iso()})
        return accepted

    async def _verify(self):
        if not self._configured():
            return ConnectionStatus(status="disconnected", detail="Save this restaurant's access token and numeric phone number ID.")
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(f"{self.graph_url}/{self.phone_number_id}",
                    params={"fields": "id,display_phone_number,verified_name"},
                    headers={"Authorization": f"Bearer {self.access_token}"})
                payload = response.json()
                if response.is_success and str(payload.get("id")) == self.phone_number_id:
                    return ConnectionStatus(status="connected", connected_number=payload.get("display_phone_number"),
                        last_connected_at=now_iso(), detail="Meta credentials verified. Confirm webhook receipt and a real reply before launch.")
        except (httpx.HTTPError, ValueError, TypeError):
            pass
        return ConnectionStatus(status="disconnected", detail="Meta verification failed. Check the token, phone number ID, permissions and server network.")

    async def get_connection_status(self):
        if self.config.get("enabled") is False:
            return ConnectionStatus(status="disconnected", detail="Messaging is paused. Connect to resume.")
        return await self._verify()
