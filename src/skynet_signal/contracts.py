import hashlib
import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CRITERIA = (
    "needs_discovery", "price_transparency", "equipment_explanation",
    "objection_handling", "next_step", "accurate_promises",
)
OUTCOMES = ("application_agreed", "declined", "deferred", "unknown")
TONES = ("positive", "neutral", "negative", "unclear")
STATUSES = ("met", "not_met", "not_applicable", "insufficient_data")


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Utterance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^u[0-9]{2,}$")
    role: Literal["seller", "customer", "system"]
    text: str = Field(min_length=1, max_length=20000)
    origin: str | None = None

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Empty utterance")
        return value


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9._:-]+$")
    employee_id: str = Field(min_length=1, max_length=160)
    employee_name: str = Field(min_length=1, max_length=160)
    started_at: datetime
    duration_seconds: int | None = Field(default=None, ge=0)
    duration_is_simulated: bool = False
    channel: str = "mobile_office"
    is_synthetic: bool = False
    dataset_split: str = Field(default="user", min_length=1, max_length=80)
    offer_id: str = Field(min_length=1)
    utterances: list[Utterance] = Field(min_length=1, max_length=500)
    provenance: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_transcript(self):
        ids = [t.id for t in self.utterances]
        if len(ids) != len(set(ids)):
            raise ValueError("Utterance IDs must be unique")
        if not any(t.role == "customer" for t in self.utterances):
            raise ValueError("At least one customer utterance is required")
        if sum(len(t.text) for t in self.utterances) > 200000:
            raise ValueError("Conversation exceeds 200000 characters")
        if self.started_at.tzinfo is None:
            raise ValueError("started_at must include a timezone")
        return self

    def prompt_input(self) -> dict:
        return {
            "conversation_id": self.conversation_id,
            "offer_id": self.offer_id,
            "utterances": [{"id": t.id, "role": t.role, "text": t.text} for t in self.utterances],
        }

    @property
    def content_hash(self) -> str:
        return digest(self.prompt_input())


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["analyze", "judge"] = "analyze"
    conversation_ids: list[str] = Field(min_length=1, max_length=5000)
    force: bool = False

    @field_validator("conversation_ids")
    @classmethod
    def unique_ids(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Duplicate conversation IDs")
        return value
