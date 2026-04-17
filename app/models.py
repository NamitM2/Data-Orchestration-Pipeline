from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class User(BaseModel):
    username: str
    full_name: str
    scopes: list[str] = Field(default_factory=list)


class TokenRequest(BaseModel):
    username: str = Field(examples=["admin"])
    password: str = Field(examples=["changeme"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime


class InputProfileRecord(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "first_name": "Grace",
                "last_name": "Hopper",
                "email": "grace.hopper@example.com",
            }
        }
    )

    first_name: str | None = Field(
        default=None,
        description="Required CSV header / JSON key: first_name",
    )
    last_name: str | None = Field(
        default=None,
        description="Required CSV header / JSON key: last_name",
    )
    email: str | None = Field(
        default=None,
        description="Required CSV header / JSON key: email",
    )


class OutputProfileRecord(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    occupation: str | None = None
    career_track: str | None = None
    status: str
    specialty_code: int | None = None
    uuid: str | None = None
    error_reason: str | None = None


class OutputManifest(BaseModel):
    total_records: int
    processed_records: int
    dead_letter_records: int
    manual_review_records: int


class JsonProcessingResponse(BaseModel):
    manifest: OutputManifest
    records: list[OutputProfileRecord]


class DeadLetterAudit(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    error_reason: str
