from __future__ import annotations

from typing import Literal, Optional
from urllib.parse import urlsplit

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

Bucket = Literal["0-5", "6-10", "11+"]
SimulatorAction = Literal["start", "pause", "resume", "step"]


class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        v = " ".join(v.strip().split())
        if len(v) < 2:
            raise ValueError("Name must be at least 2 characters")
        return v


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Invalid email address")
        return v


class PredictionRequest(BaseModel):
    over: int = Field(ge=1, le=50)
    bucket: Bucket
    innings: Optional[int] = Field(default=None, ge=1, le=2)


class ChatRequest(BaseModel):
    text: Optional[str] = Field(default=None, max_length=1000)
    message: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def resolve_text(self):
        val = self.text if self.text is not None else self.message
        if val is None or not val.strip():
            raise ValueError("Message text is required")
        self.text = val.strip()
        return self


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)

    @field_validator("question")
    @classmethod
    def clean_question(cls, v: str) -> str:
        v = " ".join(v.strip().split())
        if not v:
            raise ValueError("Question cannot be empty")
        return v


class SimulateRequest(BaseModel):
    action: SimulatorAction


class AdminRoleUpdateRequest(BaseModel):
    role: Literal["admin", "fan"]


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=256)
    auth: str = Field(min_length=10, max_length=128)


class PushSubscriptionRequest(BaseModel):
    match_id: str = Field(alias="matchId", min_length=1, max_length=64)
    endpoint: str = Field(min_length=1, max_length=2048)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower()
        trusted_push_hosts = (
            host == "fcm.googleapis.com"
            or host.endswith(".push.services.mozilla.com")
            or host.endswith(".push.apple.com")
        )
        if parsed.scheme != "https" or not trusted_push_hosts:
            raise ValueError("Endpoint must use a supported HTTPS browser push service")
        return value
