from unittest.mock import AsyncMock, MagicMock
import httpx
import pytest
from whatsapp import baileys


@pytest.mark.parametrize("action", ["connect", "get_connection_status"])
@pytest.mark.parametrize("case", ["qr", "auth", "server", "unavailable", "invalid"])
async def test_connection_reports_truthful_actionable_state(monkeypatch, action, case):
    client = AsyncMock()
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = client
    monkeypatch.setattr(baileys.httpx, "AsyncClient", factory)
    request = client.post if action == "connect" else client.get
    if case == "unavailable":
        request.side_effect = httpx.ConnectError("private network details")
    else:
        request.return_value = httpx.Response(
            {"auth": 401, "server": 500}.get(case, 200),
            json={"status": "connecting", "qr": "data:image/png;base64,test"} if case == "qr" else {"error": "private detail"})
    result = await getattr(baileys.BaileysProvider("restaurant", {}), action)()
    if case == "qr":
        assert result.status == "connecting" and result.qr_code
    else:
        assert result.status == "error" and result.detail
        assert "private" not in result.detail
        if case == "auth": assert "secrets match" in result.detail
        if case == "unavailable": assert "Start-Project.bat" in result.detail
