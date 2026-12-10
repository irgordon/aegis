"""Evidence records (ADR-0006; INV-014, INV-015, INV-016).

build_record() is a pure transformation from a completed policy decision
and its request to an immutable evidence record. It performs no I/O, reads
no clock, and touches no global state; persistence is a separate, later
concern. Construction fails closed: a field, provenance element, or
classification element that is absent, or parameters that cannot be
canonicalized, raise ValueError and no record exists.

The record's canonical form is defined in ADR-0006 — sorted-key JSON, no
whitespace, UTF-8 — and the record_id is the SHA-256 of that form, so the
identifier is also the integrity hash and is fully deterministic. The
identifier provides content integrity and deterministic identity only:
it is not a signature, and proves neither authenticity nor authorship.
"""

import hashlib
import json
import math
from dataclasses import dataclass

from aegis.api import ToolCallRequest, authorization_projection, build_projection
from aegis.policy import (
    AuthorityTier,
    CapabilityClass,
    PolicyDecision,
)

SCHEMA_VERSION = "3"

CLASSIFIED = "classified"
PRE_CLASSIFICATION = "pre_classification"


def _check_json_value(value: object, path: str) -> None:
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"parameter at {path} is not a finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _check_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"parameter at {path} has a non-string key")
            _check_json_value(item, f"{path}.{key}")
        return
    raise ValueError(f"parameter at {path} is not a JSON value: {type(value).__name__}")


_FINGERPRINT_PREFIX = "aegis:request-fingerprint:v1\n"


def fingerprint_for_projection(projection: dict[str, object]) -> str:
    """The request fingerprint of a canonical authorization projection.

    Defined here, beside the canonical serialization it depends on, so the
    decision core and execution evidence recompute it identically —
    including from the stored projection inside a committed record
    (ADR-0010, ADR-0012).
    """
    canonical = canonical_json(projection)
    digest = hashlib.sha256((_FINGERPRINT_PREFIX + canonical).encode("utf-8")).hexdigest()
    return "sha256:" + digest


def canonical_json(value: object) -> str:
    """The canonical serialization of ADR-0006 for any checked JSON value."""
    _check_json_value(value, "$")
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


@dataclass(frozen=True)
class EvidenceRecord:
    """One immutable evidence record. Facts and explanation stay separate:

    every field except `explanation` is a gateway fact (INV-015); the
    decision's reason is carried verbatim as the explanation.
    """

    record_id: str
    schema_version: str
    run_id: str
    agent_id: str
    task_id: str
    action_id: str
    tool: str
    execution_id: str | None
    attempt_number: int | None
    replay_token: str | None
    environment: str | None
    idempotency_key: str | None
    params_canonical: str
    outcome: str
    capability_class: str
    authority_tier: str
    classification_status: str
    applicable_rule: str | None
    recovery_budget_state: str
    policy_version: str
    policy_hash: str
    policy_bundle_id: str
    signer_identity: str
    deployed_at: str
    provenance_environment: str
    explanation: str
    task_scope_id: str | None = None

    def content(self) -> dict[str, object]:
        """The record content — everything the record_id binds (ADR-0006)."""
        return {
            "schema_version": self.schema_version,
            "request": build_projection(
                run_id=self.run_id,
                agent_id=self.agent_id,
                task_id=self.task_id,
                action_id=self.action_id,
                tool=self.tool,
                execution_id=self.execution_id,
                attempt_number=self.attempt_number,
                replay_token=self.replay_token,
                environment=self.environment,
                idempotency_key=self.idempotency_key,
                params=json.loads(self.params_canonical),
            ),
            "decision": {
                **({"task_scope_id": self.task_scope_id} if self.schema_version == "3" else {}),
                "outcome": self.outcome,
                "capability_class": self.capability_class,
                "authority_tier": self.authority_tier,
                "classification_status": self.classification_status,
                "applicable_rule": self.applicable_rule,
                "recovery_budget_state": self.recovery_budget_state,
            },
            "provenance": {
                "policy_version": self.policy_version,
                "policy_hash": self.policy_hash,
                "policy_bundle_id": self.policy_bundle_id,
                "signer_identity": self.signer_identity,
                "deployed_at": self.deployed_at,
                "environment": self.provenance_environment,
            },
            "explanation": self.explanation,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_json(self.content()).encode("utf-8")


def build_record(request: ToolCallRequest, decision: PolicyDecision) -> EvidenceRecord:
    """Convert one completed decision and its request into a record.

    Fails closed (ValueError) when the parameters cannot be canonicalized.
    Absent provenance or classification cannot occur here: PolicyDecision
    already enforces them at its own construction, and a decision carrying
    a sentinel is always a denial (ADR-0005).
    """
    projection = authorization_projection(request)
    params_canonical = canonical_json(projection["params"])
    projection["params"] = json.loads(params_canonical)
    if fingerprint_for_projection(projection) != decision.request_fingerprint:
        raise ValueError("request does not match the decision fingerprint")
    classified = (
        decision.capability_class is not CapabilityClass.UNCLASSIFIED
        and decision.authority_tier is not AuthorityTier.UNASSIGNED
    )

    def make(record_id: str) -> EvidenceRecord:
        return EvidenceRecord(
            record_id=record_id,
            schema_version=SCHEMA_VERSION,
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
            params_canonical=params_canonical,
            outcome=decision.outcome.value,
            capability_class=decision.capability_class.value,
            authority_tier=decision.authority_tier.value,
            classification_status=CLASSIFIED if classified else PRE_CLASSIFICATION,
            applicable_rule=decision.applicable_rule,
            recovery_budget_state=decision.recovery_budget_state,
            policy_version=decision.provenance.policy_version,
            policy_hash=decision.provenance.policy_hash,
            policy_bundle_id=decision.provenance.policy_bundle_id,
            signer_identity=decision.provenance.signer_identity,
            deployed_at=decision.provenance.deployed_at,
            provenance_environment=decision.provenance.environment,
            explanation=decision.reason,
            task_scope_id=decision.task_scope_id,
        )

    probe = make("")
    record_id = "sha256:" + hashlib.sha256(probe.canonical_bytes()).hexdigest()
    return make(record_id)
