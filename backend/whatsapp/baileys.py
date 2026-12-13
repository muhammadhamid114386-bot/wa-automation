"""Free QR-based WhatsApp provider backed by the persistent Node Baileys gateway."""
import os
import logging
import httpx

from database import now_iso
from .base import ConnectionStatus, WhatsAppProvider

logger = logging.getLogger(__name__)


class BaileysProvider(WhatsAppProvider):
    name = "baileys"

    @property
    def gateway(self) -> str:
        return (os.environ.get("WHATSAPP_GATEWAY_URL") or "http://localhost:3001").rstrip("/")

    def _headers(self) -> dict:
        return {"x-gateway-secret": os.environ.get("WHATSAPP_GATEWAY_SECRET", "")}

    def _url(self, suffix: str) -> str:
        return f"{self.gateway}/instance/{self.restaurant_id}/{suffix}"

    async def _connection(self, action: str) -> ConnectionStatus:
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await (client.post if action == "connect" else client.get)(self._url(action), headers=self._headers())
                if response.status_code in (401, 403):
                    return ConnectionStatus(status="error", detail="Baileys gateway authentication failed. Check that backend and gateway secrets match, then restart both services.")
                if not response.is_success:
                    return ConnectionStatus(status="error", detail="Baileys gateway could not complete the connection. Try Connect again and check the gateway logs.")
                data = response.json()
                if not isinstance(data, dict) or data.get("status") not in {"connected", "connecting", "disconnected", "error"}:
                    raise ValueError("Invalid gateway status")
            status = data["status"]
            return ConnectionStatus(status=status, qr_code=data.get("qr"), connected_number=data.get("number"),
                last_connected_at=now_iso() if status == "connected" else None,
                detail="Scan this QR code with WhatsApp → Linked Devices" if data.get("qr") else
                       "Baileys could not connect. Try Connect again." if status == "error" else None)
        except httpx.RequestError:
            return ConnectionStatus(status="error", detail="Baileys gateway is unavailable. Run Start-Project.bat, wait for startup, then click Connect again.")
        except (ValueError, TypeError):
            return ConnectionStatus(status="error", detail="Baileys gateway returned an invalid response. Check the gateway URL and restart the gateway.")

    async def connect(self) -> ConnectionStatus:
        return await self._connection("connect")

    async def disconnect(self) -> ConnectionStatus:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                await client.post(self._url("logout"), headers=self._headers())
        except Exception:
            pass
        return ConnectionStatus(status="disconnected", detail="Logged out", logs=[f"{now_iso()} — baileys disconnected"])

    async def send_message(self, to_phone: str, text: str) -> bool:
        if self.config.get("enabled") is False:
            return False
        # A timeout may happen after WhatsApp accepted the send.
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                response = await client.post(self._url("send"), headers=self._headers(), json={"to": to_phone, "text": text})
                return response.is_success and response.json().get("ok") is True
        except (httpx.RequestError, ValueError):
            logger.warning("Baileys send outcome uncertain")
            return False

    async def get_connection_status(self) -> ConnectionStatus:
        return await self._connection("status")

    async def get_qr_code(self) -> ConnectionStatus:
        return await self.connect()
