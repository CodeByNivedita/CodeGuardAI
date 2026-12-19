"""Allowlisted audit data. No text payloads, execution authority or output."""
from typing import Literal
from pydantic import Field

from codeguard.schemas.actions import StrictModel

SID = r"^[a-f0-9]{32}$"
DIGEST = r"^[a-f0-9]{64}$"
RULE = r"^CG-POL-(?:00[1-9]|01[0-4]|999|ALLOW-001)$"


class Usage(StrictModel):
    input_tokens: int = Field(ge=0, le=10**12)
    output_tokens: int = Field(ge=0, le=10**12)
    cost_usd_micros: int | None = Field(default=None, ge=0, le=10**15)


class AuditEvent(StrictModel):
    session_id: str = Field(pattern=SID)
    kind: Literal["CHECKPOINT", "USAGE", "SANDBOX", "SANDBOX_APPROVED",
                  "SANDBOX_TIMEOUT", "SANDBOX_VALID", "SANDBOX_INVALID", "SANDBOX_CLEANUP_UNKNOWN",
                  "TESTGUARD", "TESTGUARD_APPROVED", "TESTGUARD_COMPLETE", "TESTGUARD_INCOMPLETE",
                  "RECOVERY", "RECOVERY_REPRODUCED", "RECOVERY_APPROVED",
                  "RECOVERY_VERIFIED", "RECOVERY_RETRYABLE", "PAIR_CONFIRM_APPROVED",
                  "PATCH_APPROVED", "PATCH_BACKUP", "PATCH_APPLIED", "PATCH_PASSED",
                  "PATCH_FAILED", "PATCH_RESTORE_APPROVED", "PATCH_RESTORED", "PATCH_RESUME",
                  "SAFEFIX", "AUTOFIX_APPROVED", "FIX_CONSENT", "FIX_ACCEPTED", "FIX_REJECTED"]
    usage: Usage | None = None


class Session(StrictModel):
    session_id: str = Field(pattern=SID)
    project_key: str = Field(pattern=DIGEST)
    status: Literal["CREATED", "COMPLETED", "FAILED", "DENIED", "CANCELLED",
                    "INTERRUPTED", "INCONCLUSIVE", "BUDGET_EXHAUSTED", "CONFLICT"]
    created_at: int = Field(ge=0)
    updated_at: int = Field(ge=0)


class HistoryEntry(StrictModel):
    session_id: str = Field(pattern=SID)
    sequence: int = Field(gt=0)
    timestamp: int = Field(ge=0)
    kind: Literal["START", "POLICY", "RESULT", "END", "CHECKPOINT", "USAGE", "SANDBOX", "SANDBOX_APPROVED",
                  "SANDBOX_TIMEOUT", "SANDBOX_VALID", "SANDBOX_INVALID", "SANDBOX_CLEANUP_UNKNOWN",
                  "TESTGUARD", "TESTGUARD_APPROVED", "TESTGUARD_COMPLETE", "TESTGUARD_INCOMPLETE",
                  "RECOVERY", "RECOVERY_REPRODUCED", "RECOVERY_APPROVED",
                  "RECOVERY_VERIFIED", "RECOVERY_RETRYABLE", "PAIR_CONFIRM_APPROVED",
                  "PATCH_APPROVED", "PATCH_BACKUP", "PATCH_APPLIED", "PATCH_PASSED",
                  "PATCH_FAILED", "PATCH_RESTORE_APPROVED", "PATCH_RESTORED", "PATCH_RESUME",
                  "SAFEFIX", "AUTOFIX_APPROVED", "FIX_CONSENT", "FIX_ACCEPTED", "FIX_REJECTED"]
    action_key: str | None = Field(default=None, pattern=DIGEST)
    operation: Literal["git_status", "current_branch"] | None = None
    digest: str | None = Field(default=None, pattern=DIGEST)
    decision: Literal["ALLOW", "DENY", "REQUIRE_APPROVAL"] | None = None
    rule_id: str | None = Field(default=None, pattern=RULE)
    policy_hash: str | None = Field(default=None, pattern=DIGEST)
    approval_key: str | None = Field(default=None, pattern=DIGEST)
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
    ] | None = None
    exit_code: int | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    timed_out: bool | None = None
    usage: Usage | None = None
