import pytest
from unittest.mock import AsyncMock
from fastapi import HTTPException
from services.ai_errors import AIConnectionError, connection_error_message

@pytest.mark.parametrize("message,expected", [
    ("Cannot connect [Access is denied]", "network access is blocked"),
    ("API key not valid secret-value", "rejected the saved API key"),
    ("RESOURCE_EXHAUSTED quota", "quota or rate limit"),
    ("model not found", "model is unavailable"),
    ("connection timed out", "too long"),
    ("private-secret-value", "Cannot connect"),
])
def test_safe_errors(message,expected):
    result=connection_error_message(Exception(message))
    assert expected in result
    assert "secret-value" not in result

async def test_simulator_returns_actionable_error(monkeypatch):
    from routers import simulator
    monkeypatch.setattr(simulator.conversation_service,"handle_incoming",AsyncMock(side_effect=AIConnectionError("Network access blocked")))
    with pytest.raises(HTTPException) as exc:
        await simulator.send_sim_message(simulator.SimMessage(phone="123",text="hello"),rid="r")
    assert exc.value.status_code == 503
    assert exc.value.detail == "Network access blocked"

async def test_provider_failure_is_visible_only_when_requested(monkeypatch):
    from services import ai_service
    monkeypatch.setattr(ai_service,"_gemini_reply",AsyncMock(side_effect=RuntimeError("API key not valid private-secret-value")))
    monkeypatch.setattr(ai_service,"_system_prompt",lambda *args:"test")
    args=dict(restaurant={},ai_settings={"provider":"gemini","api_key":"test"},conversation={"id":"c"},customer={},categories=[],items=[],recent_messages=[],incoming_text="hi")
    assert await ai_service.generate_reply(**args) == (ai_service.FALLBACK,None)
    with pytest.raises(AIConnectionError,match="rejected the saved API key"):
        await ai_service.generate_reply(**args,expose_errors=True)
