from typing import Literal
from pydantic import BaseModel, Field, ConfigDict

class AIBehaviorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: Literal["gemini", "tabiai"] = "gemini"
    model: str = Field(default="gemini-3-flash-preview", min_length=1, max_length=150)
    personality: str = Field(default="friendly restaurant receptionist", max_length=2000)
    language_behavior: str = Field(default="Auto-detect and reply in English, Urdu or Roman Urdu", max_length=2000)
    upsell_enabled: bool = True
    max_upsell_attempts: int = Field(default=1, ge=0, le=5)
    human_handoff_enabled: bool = True

class AISettingsUpdate(AIBehaviorUpdate):
    api_key: str | None = Field(default=None, max_length=4096)
    remove_api_key: bool = False

class AIKeyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    api_key: str | None = Field(default=None, max_length=4096)
    remove_api_key: bool = False
