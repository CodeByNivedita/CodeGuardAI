from typing import Literal

from pydantic import Field, model_validator

from codeguard.schemas.actions import StrictModel


# Policy decision schema
class PolicyDecision(StrictModel):
    schema_version: Literal[1] = 1

    decision: Literal[
        "ALLOW",
        "REQUIRE_APPROVAL",
        "DENY",
    ]

    rule_id: str = Field(min_length=1, max_length=128)

    explanation: str = Field(min_length=1, max_length=2048)

    policy_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )


# Execution permit schema
class ExecutionPermit(StrictModel):
    schema_version: Literal[1] = 1

    action_digest: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    canonical_scope: str = Field(
        min_length=1,
        max_length=4096,
    )

    policy_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    snapshot_hash: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{64}$",
    )

    expires_at: int = Field(gt=0)

    nonce: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )


# Execution result schema
class ExecutionResult(StrictModel):
    schema_version: Literal[1] = 1

    action_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )

    exit_code: int | None = None

    stdout: str = Field(
        default="",
        max_length=65536,
    )

    stderr: str = Field(
        default="",
        max_length=65536,
    )

    duration_ms: int = Field(ge=0)

    timed_out: bool = False

    status: Literal[
        "SUCCESS",
        "FAILED",
        "DENIED",
        "TIMEOUT",
        "CANCELLED",
        "INVALID_INPUT",
        "CONFLICT",
        "INCONCLUSIVE",
        "BUDGET_EXHAUSTED",
    ]

    @model_validator(mode="after")
    def validate_consistency(self) -> "ExecutionResult":

        if self.status == "SUCCESS":
            if self.exit_code != 0 or self.timed_out:
                raise ValueError(
                    "Successful execution requires exit code 0 "
                    "and no timeout."
                )

        if self.timed_out != (self.status == "TIMEOUT"):
            raise ValueError(
                "Timeout flag and execution status must match."
            )

        return self


# Session lifecycle statuses
SessionStatus = Literal[
    "CREATED",
    "PLANNED",
    "VALIDATED",
    "AWAITING_APPROVAL",
    "EXECUTING",
    "VERIFYING",
    "VERIFIED",
    "APPLIED",
    "RELEASED",
    "DENIED",
    "CANCELLED",
    "FAILED",
    "INCONCLUSIVE",
    "BUDGET_EXHAUSTED",
    "CONFLICT",
]