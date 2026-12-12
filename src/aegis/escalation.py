"""Escalation assembly: the nine-field T2 escalation object (ADR-0013).

build_escalation() is a pure function of the request, its PENDING
decision, the policy bundle, and an explicit deadline input. Every field
is derived from those facts; assembly for a non-pending decision, or
without a deadline, fails closed. The assembled escalation carries a
content-derived identifier that binds the escalation to the exact
request fingerprint, the bound task scope, and the nine fields.
"""

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime

from aegis.api import Escalation, ToolCallRequest, authorization_projection
from aegis.engine import PolicyBundle
from aegis.evidence import canonical_json, fingerprint_for_projection
from aegis.policy import CapabilityClass, DecisionOutcome, PolicyDecision

_DOMAIN_PREFIX = "aegis:escalation:v1\n"
_CLASS_IMPACT = {
    CapabilityClass.L0: "Informational: read-only data gathering with no state change.",
    CapabilityClass.L1: "Bounded mutation: sandboxed or non-authoritative state change.",
    CapabilityClass.L2: "High-risk mutation: systems of record or external communications.",
    CapabilityClass.L3: "Irreversible or highly sensitive action with lasting effect.",
    CapabilityClass.UNCLASSIFIED: "Unclassified capability: impact is not established.",
}


@dataclass(frozen=True)
class AssembledEscalation:
    escalation_id: str
    request_fingerprint: str
    task_scope_id: str | None
    escalation: Escalation

    def content(self) -> dict[str, object]:
        e = self.escalation
        return {
            "request_fingerprint": self.request_fingerprint,
            "task_scope_id": self.task_scope_id,
            "escalation": {
                "trigger": e.trigger,
                "evidence": e.evidence,
                "decision": e.decision,
                "options": e.options,
                "recommendation": e.recommendation,
                "impact": e.impact,
                "reversibility": e.reversibility,
                "default_action": e.default_action,
                "deadline": e.deadline,
            },
        }


def _reversibility(decision: PolicyDecision, bundle: PolicyBundle) -> str:
    capability = decision.capability_class
    if capability is CapabilityClass.L3:
        return "Irreversible: the action cannot be undone once executed."
    if capability is CapabilityClass.L2:
        return "Reversal is not guaranteed: " + bundle.recovery_budget.duplicate_side_effect_risk
    if capability is CapabilityClass.L1:
        return "Reversible or confined to a sandbox."
    if capability is CapabilityClass.L0:
        return "Read-only: nothing is changed by execution."
    return "Not established: the capability is unclassified."


def _parse_utc_timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)",
        value,
    ):
        raise ValueError(f"{field} must be a full UTC timestamp ending in Z or +00:00")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} contains an invalid date or time") from exc


def is_escalation_expired(
    deadline: str, *, receipt_time: str | None, evaluation_time: str | None = None
) -> bool:
    """Determine expiry from explicit UTC observations. None receipt means confirmed absence."""
    cutoff = _parse_utc_timestamp(deadline, "deadline")
    observed_at = _parse_utc_timestamp(evaluation_time, "evaluation_time")
    if receipt_time is None:
        return observed_at > cutoff
    received_at = _parse_utc_timestamp(receipt_time, "receipt_time")
    if received_at > observed_at:
        raise ValueError("receipt_time cannot be after evaluation_time")
    return observed_at > cutoff and received_at > cutoff


def build_escalation(
    request: ToolCallRequest,
    decision: PolicyDecision,
    bundle: PolicyBundle,
    *,
    deadline: str | None = None,
) -> AssembledEscalation:
    """Assemble the nine-field escalation for a PENDING decision.

    The deadline must be an explicit UTC timestamp. Its spelling is bound into the ID.
    """
    if decision.outcome is not DecisionOutcome.PENDING:
        raise ValueError("escalations are assembled only for pending decisions")
    projection = authorization_projection(request)
    params = canonical_json(projection["params"])
    projection["params"] = json.loads(params)
    if fingerprint_for_projection(projection) != decision.request_fingerprint:
        raise ValueError("request does not match the pending decision")
    if bundle.provenance != decision.provenance:
        raise ValueError("policy provenance does not match the pending decision")
    if deadline is None:
        raise ValueError("deadline is required")
    _parse_utc_timestamp(deadline, "deadline")
    if decision.reason.startswith("recovery budget exhausted"):
        recommendation = (
            "Suspend and do not approve while the recovery budget is exhausted; "
            "the gateway states no preference beyond that fact."
        )
    else:
        recommendation = (
            "Approve only the exact fingerprinted request if it matches the task's "
            "intent; the gateway states no preference between approval and denial."
        )
    protected = decision.protected
    protected_evidence = ""
    protected_decision = ""
    if protected is not None:
        identity = protected.checked_identity
        identity_segment = (
            f"target_identity={identity[0]}:{identity[1]}; " if identity is not None else ""
        )
        protected_evidence = (
            f"protected_rule={protected.rule_id}; "
            f"protected_path={protected.path}; "
            f"protected_field={protected.field}; "
            f"protected_verdict={protected.verdict.value}; "
            f"checked_digest={protected.checked_digest}; "
            f"proposed_digest={protected.proposed_digest}; "
            f"dependencies_added={canonical_json(list(protected.added))}; "
            f"dependencies_removed={canonical_json(list(protected.removed))}; "
            f"{identity_segment}"
        )
        protected_decision = (
            f" This is a protected change to {protected.path} under rule "
            f"{protected.rule_id}: dependencies added "
            f"{canonical_json(list(protected.added))}, removed "
            f"{canonical_json(list(protected.removed))}, against checked "
            f"baseline {protected.checked_digest}."
        )
    escalation = Escalation(
        trigger=(
            f"Authority tier {decision.authority_tier.value} requires human "
            f"authorization for tool {request.tool} under rule "
            f"{decision.applicable_rule or 'none'}."
        ),
        evidence=(
            f"request_fingerprint={decision.request_fingerprint}; "
            f"tool={request.tool}; "
            f"capability_class={decision.capability_class.value}; "
            f"authority_tier={decision.authority_tier.value}; "
            f"policy_bundle={bundle.provenance.policy_bundle_id}; "
            f"policy_version={bundle.provenance.policy_version}; "
            f"{protected_evidence}"
            f"provenance={canonical_json(asdict(decision.provenance))}"
        ),
        decision=(
            f"Authorize execution of {request.tool} (action {request.action_id}) "
            f"with params {params}.{protected_decision}"
        ),
        options=(
            "approve the exact request; deny the request; suspend and preserve state (the default)"
        ),
        recommendation=recommendation,
        impact=_CLASS_IMPACT[decision.capability_class],
        reversibility=_reversibility(decision, bundle),
        default_action="suspend and preserve state",
        deadline=deadline,
    )

    def make(escalation_id: str) -> AssembledEscalation:
        return AssembledEscalation(
            escalation_id=escalation_id,
            request_fingerprint=decision.request_fingerprint,
            task_scope_id=decision.task_scope_id,
            escalation=escalation,
        )

    probe = make("")
    digest = hashlib.sha256(
        (_DOMAIN_PREFIX + canonical_json(probe.content())).encode("utf-8")
    ).hexdigest()
    return make("sha256:" + digest)
