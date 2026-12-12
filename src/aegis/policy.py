"""Policy engine contract types (docs/POLICY_ENGINE.md).

These are pure data types for the policy engine's inputs and outputs. The
decision logic itself is a later phase; nothing here evaluates policy,
executes tools, or writes state (the spec's side-effect free requirement).
"""

import math
import re
from dataclasses import FrozenInstanceError, dataclass
from enum import Enum
from typing import Any

from aegis.boundary_detector import ProtectedAssessment

_FINGERPRINT_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


class CapabilityClass(Enum):
    """Risk classes (POLICY_ENGINE: Capability Classes).

    UNCLASSIFIED is a sentinel, not a risk class (ADR-0005): it marks a
    decision produced before successful policy classification. It takes no
    part in class ordering and never matches a policy rule.
    """

    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    UNCLASSIFIED = "UNCLASSIFIED"


class AuthorityTier(Enum):
    """Who may resolve a situation (POLICY_ENGINE: Authority Tiers).

    Capability classes describe risk; authority tiers describe resolution.
    One does not replace the other, and both must be present in policy.

    UNASSIGNED is a sentinel, not a tier (ADR-0005): it marks a decision
    produced before successful policy classification. It takes no part in
    tier ordering and never matches a policy rule.
    """

    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"
    UNASSIGNED = "UNASSIGNED"


class DecisionOutcome(Enum):
    """The policy engine's answers (POLICY_ENGINE: Outputs, Recovery Budgets).

    Allow, deny, and pending approval are the core answers. BLOCKED is the
    recovery-budget answer: when the budget is exhausted and no T2 decision
    exists, the engine returns BLOCKED (distinct from denied and failed,
    INV-021).
    """

    ALLOW = "allow"
    DENY = "deny"
    PENDING = "pending"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class PolicyProvenance:
    """Provenance every policy decision must expose (POLICY_ENGINE)."""

    policy_version: str
    policy_hash: str
    policy_bundle_id: str
    signer_identity: str
    deployed_at: str
    environment: str

    def __post_init__(self) -> None:
        for field in (
            "policy_version",
            "policy_hash",
            "policy_bundle_id",
            "signer_identity",
            "deployed_at",
            "environment",
        ):
            if not getattr(self, field):
                raise ValueError(f"provenance field {field!r} must be non-empty")


def _nonnegative_float(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field} must be a number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{field} must be a finite nonnegative float") from exc
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{field} must be a finite nonnegative float")
    return number


@dataclass(frozen=True)
class RecoveryFacts:
    cumulative_cost: float | None = None
    elapsed_seconds: float | None = None
    attempts_for_signature: int | None = None
    meaningful_progress: bool | None = None
    state_integrity_ok: bool | None = None
    duplicate_side_effect_risk: bool | None = None


@dataclass(frozen=True)
class RecoveryBudget:
    """A recovery budget (POLICY_ENGINE: Recovery Budgets).

    Budgets are policy data. Every field the spec requires is required here.
    """

    max_cumulative_cost: float
    max_elapsed_seconds: float
    max_attempts_per_error_signature: int
    required_meaningful_progress: str
    state_integrity_requirement: str
    duplicate_side_effect_risk: str
    is_idempotent: bool

    def __post_init__(self) -> None:
        cost, elapsed = self._validated_limits()
        object.__setattr__(self, "max_cumulative_cost", cost)
        object.__setattr__(self, "max_elapsed_seconds", elapsed)

    def _validated_limits(self) -> tuple[float, float]:
        cost = _nonnegative_float(self.max_cumulative_cost, "max_cumulative_cost")
        elapsed = _nonnegative_float(self.max_elapsed_seconds, "max_elapsed_seconds")
        if not isinstance(self.max_attempts_per_error_signature, int) or isinstance(
            self.max_attempts_per_error_signature, bool
        ):
            raise TypeError("max_attempts_per_error_signature must be an integer")
        if self.max_attempts_per_error_signature < 1:
            raise ValueError("max_attempts_per_error_signature must be at least 1")
        for field in (
            "required_meaningful_progress",
            "state_integrity_requirement",
            "duplicate_side_effect_risk",
        ):
            value = getattr(self, field)
            if not isinstance(value, str) or not value:
                raise ValueError(f"budget field {field!r} must be a non-empty string")
        if not isinstance(self.is_idempotent, bool):
            raise TypeError("is_idempotent must be a boolean")
        return cost, elapsed

    def __setstate__(self, state: dict[str, Any]) -> None:
        if vars(self):
            raise FrozenInstanceError("cannot restore over an initialized recovery budget")
        restored = RecoveryBudget(**state)
        vars(self).update(vars(restored))


def derive_budget_exhausted(budget: RecoveryBudget, facts: RecoveryFacts | None) -> bool:
    """Derive exhaustion for recovery, or validate the budget for an initial operation."""
    if not isinstance(budget, RecoveryBudget):
        raise TypeError("an active recovery budget is required")
    cost_limit, time_limit = budget._validated_limits()
    if facts is None:
        return False
    if not isinstance(facts, RecoveryFacts):
        raise TypeError("recovery_facts must be RecoveryFacts")
    cost = facts.cumulative_cost
    if cost is not None:
        cost = _nonnegative_float(cost, "cumulative_cost")
    elapsed = facts.elapsed_seconds
    if elapsed is not None:
        elapsed = _nonnegative_float(elapsed, "elapsed_seconds")
    attempts = facts.attempts_for_signature
    if attempts is not None:
        if not isinstance(attempts, int) or isinstance(attempts, bool):
            raise TypeError("attempts_for_signature must be an integer")
        if attempts < 0:
            raise ValueError("attempts_for_signature must not be negative")
    for field in ("meaningful_progress", "state_integrity_ok", "duplicate_side_effect_risk"):
        value = getattr(facts, field)
        if value is not None and not isinstance(value, bool):
            raise TypeError(f"{field} must be a boolean when observed")
    return (
        (cost is not None and cost >= cost_limit)
        or (elapsed is not None and elapsed >= time_limit)
        or (attempts is not None and attempts >= budget.max_attempts_per_error_signature)
        or facts.meaningful_progress is False
        or facts.state_integrity_ok is not True
        or facts.duplicate_side_effect_risk is True
    )


@dataclass(frozen=True)
class PolicyDecision:
    """One policy engine decision (POLICY_ENGINE: Outputs).

    Pure construction only: building this record evaluates nothing and
    records nothing. Recording is a separate, later concern.
    """

    outcome: DecisionOutcome
    reason: str
    capability_class: CapabilityClass
    authority_tier: AuthorityTier
    recovery_budget_state: str
    provenance: PolicyProvenance
    request_fingerprint: str
    task_scope_id: str | None = None
    applicable_rule: str | None = None
    protected: ProtectedAssessment | None = None

    def __post_init__(self) -> None:
        if not _FINGERPRINT_PATTERN.match(self.request_fingerprint):
            raise ValueError("a decision must carry a valid request fingerprint (ADR-0010)")
        if not self.reason:
            raise ValueError("a decision must include a reason")
        if not self.recovery_budget_state:
            raise ValueError("a decision must include the recovery budget state")
        has_sentinel = (
            self.capability_class is CapabilityClass.UNCLASSIFIED
            or self.authority_tier is AuthorityTier.UNASSIGNED
        )
        if has_sentinel and self.outcome is not DecisionOutcome.DENY:
            raise ValueError(
                "a decision carrying UNCLASSIFIED/UNASSIGNED must be a denial (ADR-0005)"
            )
