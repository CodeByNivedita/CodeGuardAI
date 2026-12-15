"""Only inert values cross the planner boundary."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Operation = Literal["git_status", "current_branch"]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", hide_input_in_errors=True)


class Decision(Strict):
    intent: Literal["git_status", "current_branch", "ambiguous", "unsupported"]


class Proposal(Strict):
    schema_version: Literal["1"] = "1"
    status: Literal["proposed", "ambiguous", "unsupported", "private", "budget_exhausted",
                    "timeout", "unavailable", "invalid_response", "audit_failed"]
    operation: Operation | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.status == "proposed") != (self.operation is not None):
            raise ValueError("Only proposals carry an operation")
        return self


class Settings(Strict):
    # Trusted backend configuration. Prices are integer micro-USD per million tokens.
    model: str = Field(pattern=r"^[a-zA-Z0-9_.:/-]{1,100}$")
    host: str = Field(default="api.openai.com", pattern=r"^[A-Za-z0-9.-]{1,253}$")
    cloud: bool = False
    input_rate: int = Field(gt=0, le=10**10)
    output_rate: int = Field(gt=0, le=10**10)
    max_tokens: int = Field(default=15000, ge=1, le=15000)
    max_micros: int = Field(default=500000, ge=1, le=500000)
    max_calls: int = Field(default=3, ge=1, le=10)
    timeout: int = Field(default=15, ge=1, le=120)
    session_seconds: int = Field(default=600, ge=1, le=600)
