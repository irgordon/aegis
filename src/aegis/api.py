"""API contract types (docs/API_SPEC.md).

Raw request data is untrusted. It is parsed once, here, into strict domain
objects. MalformedRequestError identifies a deliberate parser rejection.
The execution boundary converts it to an evidenced denial at raw preparation.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Self


class Status(Enum):
    """ToolCallResponse status values and their exit codes (API_SPEC)."""

    OK = ("ok", 0)
    DENIED = ("denied", 1)
    PENDING = ("pending", 2)
    FAILED = ("failed", 3)
    BLOCKED = ("blocked", 4)

    _value_: str

    def __init__(self, value: str, exit_code: int) -> None:
        self._value_ = value
        self.exit_code = exit_code

    @classmethod
    def from_value(cls, value: str) -> Self:
        for member in cls:
            if member.value == value:
                return member
        raise ValueError(f"unknown status value: {value!r}")


class MalformedRequestError(ValueError):
    def __init__(self, field_path: str, reason: str) -> None:
        self.field_path = field_path
        super().__init__(f"{field_path}: {reason}")


def _require_str(data: dict[str, object], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value:
        raise MalformedRequestError(f"request.{field}", "required non-empty string")
    return value


def _optional_str(data: dict[str, object], field: str) -> str | None:
    value = data.get(field)
    if value is None:
        return None
    if not isinstance(value, str):
        raise MalformedRequestError(f"request.{field}", "must be a string when present")
    return value


@dataclass(frozen=True)
class ToolCallRequest:
    """A tool execution request (API_SPEC: ToolCallRequest)."""

    run_id: str
    agent_id: str
    task_id: str
    action_id: str
    tool: str
    params: dict[str, object]
    execution_id: str | None = None
    attempt_number: int | None = None
    replay_token: str | None = None
    environment: str | None = None
    idempotency_key: str | None = None

    @classmethod
    def from_dict(cls, data: object) -> Self:
        if not isinstance(data, dict):
            raise MalformedRequestError("request", "must be a JSON object")
        params = data.get("params")
        if not isinstance(params, dict):
            raise MalformedRequestError("request.params", "required object")
        attempt = data.get("attempt_number")
        if attempt is not None and (not isinstance(attempt, int) or isinstance(attempt, bool)):
            raise MalformedRequestError("request.attempt_number", "must be an integer when present")
        return cls(
            run_id=_require_str(data, "run_id"),
            agent_id=_require_str(data, "agent_id"),
            task_id=_require_str(data, "task_id"),
            action_id=_require_str(data, "action_id"),
            tool=_require_str(data, "tool"),
            params=params,
            execution_id=_optional_str(data, "execution_id"),
            attempt_number=attempt,
            replay_token=_optional_str(data, "replay_token"),
            environment=_optional_str(data, "environment"),
            idempotency_key=_optional_str(data, "idempotency_key"),
        )


def build_projection(
    *,
    run_id: str,
    agent_id: str,
    task_id: str,
    action_id: str,
    tool: str,
    execution_id: str | None,
    attempt_number: int | None,
    replay_token: str | None,
    environment: str | None,
    idempotency_key: str | None,
    params: object,
) -> dict[str, object]:
    """The canonical authorization projection of a request (ADR-0010 §1).

    This is the single definition of the projection: evidence construction
    and fingerprint generation both use it, so the two cannot drift.
    Absent optional fields are present with value None.
    """
    return {
        "run_id": run_id,
        "agent_id": agent_id,
        "task_id": task_id,
        "action_id": action_id,
        "tool": tool,
        "execution_id": execution_id,
        "attempt_number": attempt_number,
        "replay_token": replay_token,
        "environment": environment,
        "idempotency_key": idempotency_key,
        "params": params,
    }


def authorization_projection(request: ToolCallRequest) -> dict[str, object]:
    return build_projection(
        run_id=request.run_id,
        agent_id=request.agent_id,
        task_id=request.task_id,
        action_id=request.action_id,
        tool=request.tool,
        execution_id=request.execution_id,
        attempt_number=request.attempt_number,
        replay_token=request.replay_token,
        environment=request.environment,
        idempotency_key=request.idempotency_key,
        params=request.params,
    )


@dataclass(frozen=True)
class Escalation:
    """The escalation object a pending response must carry (API_SPEC).

    All nine fields are required. A deadline passing without explicit
    approval is not approval; default_action is stated in advance.
    """

    trigger: str
    evidence: str
    decision: str
    options: str
    recommendation: str
    impact: str
    reversibility: str
    default_action: str
    deadline: str


@dataclass(frozen=True)
class ToolCallResponse:
    """An execution decision or result (API_SPEC: ToolCallResponse).

    The per-status required fields are invariants of the spec, so they are
    enforced at construction: an invalid response cannot be built.
    """

    status: Status
    result: str | None = None
    reason: str | None = None
    execution_id: str | None = None
    approval_id: str | None = None
    policy_provenance: str | None = None
    audit_event_id: str | None = None
    escalation: Escalation | None = None
    authority_tier: str | None = None
    recovery_budget_state: str | None = None
    evidence_ref: str | None = None

    @property
    def exit_code(self) -> int:
        return self.status.exit_code

    def __post_init__(self) -> None:
        if self.status is Status.DENIED and not self.reason:
            raise ValueError("a denied response must include a reason")
        if self.status is Status.PENDING and (
            not self.approval_id or not self.reason or self.escalation is None
        ):
            raise ValueError(
                "a pending response must include approval_id, reason, and an escalation"
            )
        if self.status is Status.BLOCKED and (
            not self.reason
            or not self.authority_tier
            or not self.recovery_budget_state
            or not self.evidence_ref
        ):
            raise ValueError(
                "a blocked response must include reason, authority tier, "
                "recovery budget state, and evidence reference"
            )


@dataclass(frozen=True)
class ApiError:
    """A structured error (API_SPEC: Error Model)."""

    code: str
    reason: str
    retryable: bool
    authority_tier: str | None = None
    recovery_budget_state: str | None = None
    audit_event_id: str | None = None
