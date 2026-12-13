import hmac
import math
import os
import secrets
import threading
import time

from dataclasses import dataclass

from pydantic import ValidationError

from codeguard.schemas.actions import ResolvedAction
from codeguard.schemas.context import ProjectContext
from codeguard.schemas.results import ExecutionPermit

from codeguard.security.config import (
    SafetyConfig,
    compute_policy_hash,
    validate_policy_config,
)

from codeguard.security.policy import PolicyEngine
from codeguard.security.registry import (
    validate_resolved_action,
)
from codeguard.security.repository import (
    GitRepositoryVerifier,
)


MAX_ACTIVE_PERMITS = 1024


class PermitError(ValueError):
    """Raised when a permit cannot be issued or consumed."""


@dataclass(frozen=True, slots=True)
class _PermitRecord:
    """Private authorization record."""

    action_digest: str
    canonical_scope: str
    policy_hash: str
    expires_at: int
    monotonic_deadline: float


class PermitService:
    """Issue and consume trusted single-use permits."""

    def __init__(self, config: SafetyConfig) -> None:

        self._config = validate_policy_config(config)

        self._policy_hash = compute_policy_hash(
            self._config
        )

        self._engine = PolicyEngine(
            self._config,
            repository_verifier=GitRepositoryVerifier(),
        )

        self._records: dict[str, _PermitRecord] = {}

        self._lock = threading.Lock()

        self._owner_pid = os.getpid()

    def _check_process(self) -> None:
        """Prevent inherited permit stores after a fork."""

        if os.getpid() != self._owner_pid:
            raise PermitError(
                "Permit service belongs to another process."
            )

    def _remove_expired(self) -> None:
        """Remove expired authorization records."""

        wall_time = time.time()
        monotonic_time = time.monotonic()

        expired = [
            nonce
            for nonce, record in self._records.items()
            if (
                wall_time >= record.expires_at
                or monotonic_time >= record.monotonic_deadline
            )
        ]

        for nonce in expired:
            del self._records[nonce]

    def _authorize(
        self,
        action: ResolvedAction,
        context: ProjectContext,
    ) -> None:
        """Require a fresh, independent policy decision."""

        config = validate_policy_config(
            self._config
        )

        current_hash = compute_policy_hash(config)

        if not hmac.compare_digest(
            current_hash,
            self._policy_hash,
        ):
            raise PermitError(
                "Policy configuration changed."
            )

        decision = self._engine.evaluate(
            action,
            context,
        )

        if decision.decision != "ALLOW":
            raise PermitError(
                "Policy authorization denied."
            )

        if not hmac.compare_digest(
            decision.policy_hash,
            self._policy_hash,
        ):
            raise PermitError(
                "Policy decision binding mismatch."
            )

        validate_resolved_action(
            action,
            context,
        )

    def issue_permit(
        self,
        action: ResolvedAction,
        context: ProjectContext,
    ) -> ExecutionPermit:
        """Issue a permit after fresh authorization."""

        try:
            self._check_process()

            with self._lock:

                self._remove_expired()

                if len(self._records) >= MAX_ACTIVE_PERMITS:
                    raise PermitError(
                        "Active permit limit reached."
                    )

                self._authorize(action, context)

                nonce = secrets.token_hex(32)

                if nonce in self._records:
                    raise PermitError(
                        "Permit nonce collision."
                    )

                ttl = self._config.permit_ttl_seconds

                expires_at = math.ceil(
                    time.time() + ttl
                )

                monotonic_deadline = (
                    time.monotonic() + ttl
                )

                permit = ExecutionPermit(
                    action_digest=action.action_digest,
                    canonical_scope=action.canonical_scope,
                    policy_hash=self._policy_hash,
                    snapshot_hash=None,
                    expires_at=expires_at,
                    nonce=nonce,
                )

                self._records[nonce] = _PermitRecord(
                    action_digest=permit.action_digest,
                    canonical_scope=permit.canonical_scope,
                    policy_hash=permit.policy_hash,
                    expires_at=permit.expires_at,
                    monotonic_deadline=monotonic_deadline,
                )

                return permit

        except PermitError:
            raise

        except Exception as exc:
            raise PermitError(
                "Permit issuance failed."
            ) from exc

    def _validate_permit(
        self,
        permit: ExecutionPermit,
    ) -> ExecutionPermit:
        """Independently validate permit structure."""

        if type(permit) is not ExecutionPermit:
            raise PermitError(
                "Invalid permit type."
            )

        fields = vars(permit)

        if set(fields) != set(ExecutionPermit.model_fields):
            raise PermitError(
                "Unexpected permit fields."
            )

        if (
            type(permit.schema_version) is not int
            or permit.schema_version != 1
        ):
            raise PermitError(
                "Invalid permit schema version."
            )

        if type(permit.expires_at) is not int:
            raise PermitError(
                "Invalid permit expiration."
            )

        for value in (
            permit.action_digest,
            permit.canonical_scope,
            permit.policy_hash,
            permit.nonce,
        ):
            if type(value) is not str:
                raise PermitError(
                    "Invalid permit field type."
                )

        if permit.snapshot_hash is not None:
            raise PermitError(
                "Snapshot permits are unsupported."
            )

        try:
            return ExecutionPermit.model_validate(
                dict(fields),
                strict=True,
            )

        except ValidationError as exc:
            raise PermitError(
                "Malformed execution permit."
            ) from exc

    def consume_permit(
        self,
        permit: ExecutionPermit,
        action: ResolvedAction,
        context: ProjectContext,
    ) -> None:
        """Atomically validate and consume a permit once."""

        try:
            self._check_process()

            with self._lock:

                self._remove_expired()

                validated = self._validate_permit(
                    permit
                )

                record = self._records.get(
                    validated.nonce
                )

                if record is None:
                    raise PermitError(
                        "Unknown, expired or consumed permit."
                    )

                if not hmac.compare_digest(
                    validated.action_digest,
                    record.action_digest,
                ):
                    raise PermitError(
                        "Permit action binding mismatch."
                    )

                if (
                    validated.canonical_scope
                    != record.canonical_scope
                ):
                    raise PermitError(
                        "Permit scope binding mismatch."
                    )

                if not hmac.compare_digest(
                    validated.policy_hash,
                    record.policy_hash,
                ):
                    raise PermitError(
                        "Permit policy binding mismatch."
                    )

                if validated.expires_at != record.expires_at:
                    raise PermitError(
                        "Permit expiration was modified."
                    )

                if not hmac.compare_digest(
                    validated.policy_hash,
                    self._policy_hash,
                ):
                    raise PermitError(
                        "Permit belongs to another policy."
                    )

                # Reauthorize immediately before consumption.
                self._authorize(
                    action,
                    context,
                )

                if not hmac.compare_digest(
                    action.action_digest,
                    record.action_digest,
                ):
                    raise PermitError(
                        "Requested action does not match permit."
                    )

                if (
                    action.canonical_scope
                    != record.canonical_scope
                ):
                    raise PermitError(
                        "Requested scope does not match permit."
                    )

                if (
                    time.time() >= record.expires_at
                    or time.monotonic()
                    >= record.monotonic_deadline
                ):
                    del self._records[validated.nonce]

                    raise PermitError(
                        "Execution permit expired."
                    )

                # Atomic single-use consumption.
                del self._records[validated.nonce]

        except PermitError:
            raise

        except Exception as exc:
            raise PermitError(
                "Permit consumption failed."
            ) from exc

    def revoke_all(self) -> None:
        """Invalidate all outstanding execution permits."""

        self._check_process()

        with self._lock:
            self._records.clear()