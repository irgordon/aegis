"""Policy decision core (docs/POLICY_ENGINE.md).

evaluate() is a deterministic, side-effect-free function over typed inputs:
it writes no state, creates no approval or audit records, calls no tools,
and reads no clock. The same inputs always produce the same decision
(INV-006). Recording a decision is a later phase's concern, outside this
module (POLICY_ENGINE: Side-Effect Free Requirement).

Fail-closed rules implemented here, in evaluation order:

1. A tool with no rule in the bundle is denied (unknown tools deny).
2. A rule missing its capability class or authority tier is denied
   (missing classification denies; a missing or ambiguous tier fails
   closed).
3. A T3 rule is denied, even when approval is presented (no single
   approval can authorize a T3 action).
4. When the recovery budget is exhausted, the outcome is BLOCKED when no
   T2 decision exists, and PENDING when a T2 decision exists.
5. Class rules: L0/L1 allow at tiers T0/T1; L2 requires approval unless
   the rule itself is the policy-defined safer path (tier T1 with a
   recorded rationale); L3 approvable requires approval. A T2 tier means
   pending until a bound approval is presented as an input fact.

Protected changes (ADR-0042): the detector's assessment is likewise an
input fact. An indeterminate assessment denies; a protected assessment
without a bound protected approval is PENDING, whatever the class
rules would otherwise say; a protected approval satisfies only the
protected requirement and never overrides a denial or a prohibition.

Approval is an input fact, never something the engine seeks or grants.
Deadlines are not an input at all: a deadline cannot grant authority
(INV-020).
"""

import hashlib
from collections.abc import Mapping
from copy import copy
from dataclasses import FrozenInstanceError, asdict, dataclass
from types import MappingProxyType
from typing import Any, Self

from aegis.api import ToolCallRequest, authorization_projection
from aegis.boundary_detector import (
    DEPENDENCIES_FIELD,
    ProtectedAction,
    ProtectedAssessment,
    ProtectedVerdict,
)
from aegis.evidence import canonical_json, fingerprint_for_projection
from aegis.policy import (
    AuthorityTier,
    CapabilityClass,
    DecisionOutcome,
    PolicyDecision,
    PolicyProvenance,
    RecoveryBudget,
)
from aegis.scope import TaskScope, normalize_repo_path


def request_fingerprint(request: ToolCallRequest) -> str:
    """The fingerprint of the exact request evaluated (ADR-0010 §1).

    Built from the same shared authorization projection that evidence
    construction uses, so a fingerprint is always recomputable from a
    committed evidence record. Non-JSON parameters fail closed here:
    canonicalization raises ValueError before any decision exists.
    """
    return fingerprint_for_projection(authorization_projection(request))


@dataclass(frozen=True)
class ToolRule:
    """One tool's classification in a policy bundle.

    Class and tier may be absent in policy data; evaluation denies such a
    rule (missing classification). Wrong-typed policy data is malformed and
    rejected by PolicyBundle.from_dict before evaluation ever runs.
    """

    tool: str
    capability_class: CapabilityClass | None = None
    authority_tier: AuthorityTier | None = None
    safer_path_rationale: str | None = None


def _require_str(data: dict[str, object], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f"policy field {field!r} is required and must be a non-empty string")
    return value


def _reject_unknown_fields(
    data: dict[str, object], allowed: tuple[str, ...], location: str
) -> None:
    for key in data:
        if key not in allowed:
            raise ValueError(f"{location}: unknown field {key!r}")


def _parse_rule(data: object, index: int) -> ToolRule:
    if not isinstance(data, dict):
        raise ValueError("each policy rule must be an object")
    _reject_unknown_fields(
        data,
        ("tool", "capability_class", "authority_tier", "safer_path_rationale"),
        f"rules[{index}]",
    )
    tool = _require_str(data, "tool")
    raw_class = data.get("capability_class")
    raw_tier = data.get("authority_tier")
    capability = None
    tier = None
    if raw_class is not None:
        if not isinstance(raw_class, str):
            raise ValueError("rule field 'capability_class' must be a string")
        capability = CapabilityClass(raw_class)
        if capability is CapabilityClass.UNCLASSIFIED:
            raise ValueError("rule field 'capability_class' must not be UNCLASSIFIED")
    if raw_tier is not None:
        if not isinstance(raw_tier, str):
            raise ValueError("rule field 'authority_tier' must be a string")
        tier = AuthorityTier(raw_tier)
        if tier is AuthorityTier.UNASSIGNED:
            raise ValueError("rule field 'authority_tier' must not be UNASSIGNED")
    rationale = data.get("safer_path_rationale")
    if rationale is not None and not isinstance(rationale, str):
        raise ValueError("rule field 'safer_path_rationale' must be a string")
    return ToolRule(
        tool=tool,
        capability_class=capability,
        authority_tier=tier,
        safer_path_rationale=rationale,
    )


def _parse_budget(data: object) -> RecoveryBudget:
    if not isinstance(data, dict):
        raise ValueError("policy field 'recovery_budget' is required and must be an object")
    _reject_unknown_fields(
        data,
        (
            "max_cumulative_cost",
            "max_elapsed_seconds",
            "max_attempts_per_error_signature",
            "required_meaningful_progress",
            "state_integrity_requirement",
            "duplicate_side_effect_risk",
            "is_idempotent",
        ),
        "recovery_budget",
    )
    for field in ("max_cumulative_cost", "max_elapsed_seconds"):
        if field not in data:
            raise ValueError(f"budget field {field!r} is required")
    attempts = data.get("max_attempts_per_error_signature")
    if not isinstance(attempts, int) or isinstance(attempts, bool):
        raise ValueError("budget field 'max_attempts_per_error_signature' must be an integer")
    return RecoveryBudget(
        max_cumulative_cost=data["max_cumulative_cost"],
        max_elapsed_seconds=data["max_elapsed_seconds"],
        max_attempts_per_error_signature=attempts,
        required_meaningful_progress=_require_str(data, "required_meaningful_progress"),
        state_integrity_requirement=_require_str(data, "state_integrity_requirement"),
        duplicate_side_effect_risk=_require_str(data, "duplicate_side_effect_risk"),
        is_idempotent=_require_bool(data),
    )


def _require_bool(data: dict[str, object]) -> bool:
    value = data.get("is_idempotent")
    if not isinstance(value, bool):
        raise ValueError("budget field 'is_idempotent' is required and must be a boolean")
    return value


def _parse_protected_actions(data: object) -> tuple[ProtectedAction, ...]:
    if not isinstance(data, list):
        raise ValueError("policy field 'protected_actions' must be a list")
    actions: list[ProtectedAction] = []
    seen: set[tuple[str, str]] = set()
    for index, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise ValueError(f"protected_actions[{index}] must be an object")
        _reject_unknown_fields(entry, ("path", "field", "rule_id"), f"protected_actions[{index}]")
        path = _require_str(entry, "path")
        key = (path, _require_str(entry, "field"))
        if key in seen:
            raise ValueError(f"duplicate protected action for path {path!r} and field {key[1]!r}")
        seen.add(key)
        actions.append(
            ProtectedAction(path=path, field=key[1], rule_id=_require_str(entry, "rule_id"))
        )
    return tuple(sorted(actions, key=lambda action: (action.path, action.field, action.rule_id)))


@dataclass(frozen=True, slots=True, init=False)
class PolicyBundle:
    """An active policy bundle: provenance, tool rules, recovery budget."""

    provenance: PolicyProvenance
    rules: Mapping[str, ToolRule]
    recovery_budget: RecoveryBudget
    protected_actions: tuple[ProtectedAction, ...]

    def __init__(
        self,
        provenance: PolicyProvenance,
        rules: Mapping[str, ToolRule],
        recovery_budget: RecoveryBudget,
        protected_actions: tuple[ProtectedAction, ...] = (),
    ) -> None:
        if hasattr(self, "rules"):
            raise FrozenInstanceError("cannot reinitialize a policy bundle")
        frozen_rules = MappingProxyType({key: copy(rule) for key, rule in rules.items()})
        for key, rule in frozen_rules.items():
            if key != rule.tool:
                raise ValueError(f"rule key {key!r} does not match declared tool {rule.tool!r}")
        object.__setattr__(self, "rules", frozen_rules)
        object.__setattr__(self, "recovery_budget", copy(recovery_budget))
        seen: set[str] = set()
        snapshots: list[ProtectedAction] = []
        for supplied in protected_actions:
            if not isinstance(supplied, ProtectedAction):
                raise ValueError("protected_actions must contain ProtectedAction entries")
            action = ProtectedAction(supplied.path, supplied.field, supplied.rule_id)
            normalize_repo_path(action.path)
            if not isinstance(action.rule_id, str) or not action.rule_id:
                raise ValueError("protected rule_id must be a non-empty string")
            if action.field != DEPENDENCIES_FIELD:
                raise ValueError(
                    f"unsupported protected field {action.field!r} for path {action.path!r}; "
                    f"this increment supports only {DEPENDENCIES_FIELD!r}"
                )
            if action.path in seen:
                raise ValueError(
                    f"multiple protected actions configured for path {action.path!r}; "
                    "one rule per path is supported in this increment"
                )
            seen.add(action.path)
            snapshots.append(action)
        ordered_actions = tuple(
            sorted(
                snapshots,
                key=lambda action: (action.path, action.field, action.rule_id),
            )
        )
        object.__setattr__(self, "protected_actions", ordered_actions)

        metadata = asdict(provenance)
        del metadata["policy_hash"]
        budget = asdict(self.recovery_budget)
        budget["max_cumulative_cost"] = float(self.recovery_budget.max_cumulative_cost).hex()
        budget["max_elapsed_seconds"] = float(self.recovery_budget.max_elapsed_seconds).hex()
        payload: dict[str, object] = {
            "provenance": metadata,
            "recovery_budget": budget,
            "rules": {
                key: {
                    "tool": rule.tool,
                    "capability_class": rule.capability_class.value
                    if rule.capability_class
                    else None,
                    "authority_tier": rule.authority_tier.value if rule.authority_tier else None,
                    "safer_path_rationale": rule.safer_path_rationale,
                }
                for key, rule in frozen_rules.items()
            },
        }
        if ordered_actions:
            payload["protected_actions"] = [
                {"path": action.path, "field": action.field, "rule_id": action.rule_id}
                for action in ordered_actions
            ]
        encoded = ("aegis:policy-bundle:v1\n" + canonical_json(payload)).encode("utf-8")
        policy_hash = "sha256:" + hashlib.sha256(encoded).hexdigest()
        object.__setattr__(
            self, "provenance", PolicyProvenance(policy_hash=policy_hash, **metadata)
        )

    def __getstate__(self) -> dict[str, object]:
        return {
            "provenance": self.provenance,
            "rules": dict(self.rules),
            "recovery_budget": self.recovery_budget,
            "protected_actions": self.protected_actions,
        }

    def __setstate__(self, state: dict[str, Any]) -> None:
        PolicyBundle.__init__(self, **state)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> Self:
        if not isinstance(data, dict):
            raise ValueError("policy bundle must be an object")
        _reject_unknown_fields(
            data,
            (
                "policy_version",
                "policy_hash",
                "policy_bundle_id",
                "signer_identity",
                "deployed_at",
                "environment",
                "rules",
                "recovery_budget",
                "protected_actions",
            ),
            "bundle",
        )
        provenance = PolicyProvenance(
            policy_version=_require_str(data, "policy_version"),
            policy_hash=_require_str(data, "policy_hash"),
            policy_bundle_id=_require_str(data, "policy_bundle_id"),
            signer_identity=_require_str(data, "signer_identity"),
            deployed_at=_require_str(data, "deployed_at"),
            environment=_require_str(data, "environment"),
        )
        raw_rules = data.get("rules")
        if not isinstance(raw_rules, list):
            raise ValueError("policy field 'rules' is required and must be a list")
        rules: dict[str, ToolRule] = {}
        for index, raw_rule in enumerate(raw_rules):
            rule = _parse_rule(raw_rule, index)
            if rule.tool in rules:
                raise ValueError(f"duplicate policy rule for tool {rule.tool!r}")
            rules[rule.tool] = rule
        return cls(
            provenance=provenance,
            rules=rules,
            recovery_budget=_parse_budget(data.get("recovery_budget")),
            protected_actions=_parse_protected_actions(data.get("protected_actions", [])),
        )


def evaluate(
    request: ToolCallRequest,
    bundle: PolicyBundle,
    *,
    budget_state: str,
    budget_exhausted: bool = False,
    approved: bool = False,
    task_scope: TaskScope | None = None,
    protected: ProtectedAssessment | None = None,
    protected_approved: bool = False,
) -> PolicyDecision:
    """Decide one tool call against one policy bundle. Pure and deterministic."""
    fingerprint = request_fingerprint(request)
    bound_scope_id = (
        task_scope.scope_id
        if task_scope is not None and task_scope.task_id == request.task_id
        else None
    )

    def decide(
        outcome: DecisionOutcome,
        reason: str,
        capability: CapabilityClass,
        tier: AuthorityTier,
        rule_name: str | None,
    ) -> PolicyDecision:
        return PolicyDecision(
            outcome=outcome,
            reason=reason,
            capability_class=capability,
            authority_tier=tier,
            recovery_budget_state=budget_state,
            provenance=bundle.provenance,
            request_fingerprint=fingerprint,
            task_scope_id=bound_scope_id,
            applicable_rule=rule_name,
            protected=protected,
        )

    rule = bundle.rules.get(request.tool)
    if rule is None:
        return decide(
            DecisionOutcome.DENY,
            f"unknown tool {request.tool!r}: no rule in policy bundle, denied by default",
            CapabilityClass.UNCLASSIFIED,
            AuthorityTier.UNASSIGNED,
            None,
        )
    if rule.capability_class is None or rule.authority_tier is None:
        return decide(
            DecisionOutcome.DENY,
            f"tool {request.tool!r} has no complete classification in policy, denied",
            rule.capability_class or CapabilityClass.UNCLASSIFIED,
            rule.authority_tier or AuthorityTier.UNASSIGNED,
            request.tool,
        )

    capability = rule.capability_class
    tier = rule.authority_tier

    if tier is AuthorityTier.T3:
        return decide(
            DecisionOutcome.DENY,
            f"tool {request.tool!r} is prohibited at tier T3; no approval can authorize it",
            capability,
            tier,
            request.tool,
        )

    if budget_exhausted:
        if tier is AuthorityTier.T2:
            return decide(
                DecisionOutcome.PENDING,
                "recovery budget exhausted and a T2 human decision exists; pending escalation",
                capability,
                tier,
                request.tool,
            )
        return decide(
            DecisionOutcome.BLOCKED,
            "recovery budget exhausted and no T2 decision exists; blocked",
            capability,
            tier,
            request.tool,
        )

    if protected is not None and protected.verdict is ProtectedVerdict.INDETERMINATE:
        detail = f": {protected.reason}" if protected.reason else ""
        return decide(
            DecisionOutcome.DENY,
            f"protected change inspection under rule {protected.rule_id!r} on "
            f"{protected.path!r} is indeterminate{detail}; the write is denied (fail closed)",
            capability,
            tier,
            request.tool,
        )

    if (
        protected is not None
        and protected.verdict is ProtectedVerdict.PROTECTED
        and not protected_approved
    ):
        return decide(
            DecisionOutcome.PENDING,
            f"protected change under rule {protected.rule_id!r} on {protected.path!r} "
            f"({protected.field}) requires human elevation bound to the exact change: "
            f"checked {protected.checked_digest}, proposed {protected.proposed_digest}",
            capability,
            tier,
            request.tool,
        )

    if approved:
        return decide(
            DecisionOutcome.ALLOW,
            f"tool {request.tool!r} covered by a bound approval presented for this request",
            capability,
            tier,
            request.tool,
        )

    if capability in (CapabilityClass.L0, CapabilityClass.L1) and tier in (
        AuthorityTier.T0,
        AuthorityTier.T1,
    ):
        return decide(
            DecisionOutcome.ALLOW,
            f"tool {request.tool!r} is {capability.value} at tier {tier.value} under policy",
            capability,
            tier,
            request.tool,
        )

    rationale = rule.safer_path_rationale
    if (
        capability is CapabilityClass.L2
        and tier is AuthorityTier.T1
        and isinstance(rationale, str)
        and bool(rationale.strip())
    ):
        return decide(
            DecisionOutcome.ALLOW,
            f"tool {request.tool!r} follows the policy-defined safer path to T1: {rationale}",
            capability,
            tier,
            request.tool,
        )

    return decide(
        DecisionOutcome.PENDING,
        f"tool {request.tool!r} is {capability.value} at tier {tier.value}; "
        "human approval required",
        capability,
        tier,
        request.tool,
    )
