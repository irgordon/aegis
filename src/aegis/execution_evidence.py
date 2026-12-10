"""Execution evidence: the second record family (ADR-0012).

build_execution_record() is a pure transformation from a committed
decision record, its decision, and the mediator's execution result (when
mediation was invoked) to an immutable execution record bound to the
decision record by identifier and request fingerprint. Construction fails
closed when the inputs do not demonstrably belong together. Read content
is never recorded — only its hash and byte count. record_execution()
coordinates construction with persistence through an existing
EvidenceStore; a storage failure is returned as an outcome alongside the
record, and never presented as a rollback of the execution.
"""

import hashlib
from dataclasses import dataclass

from aegis.api import ToolCallRequest
from aegis.evidence import EvidenceRecord, build_record, canonical_json
from aegis.mediator import ExecutionResult
from aegis.policy import DecisionOutcome, PolicyDecision
from aegis.storage import EvidenceStore, PutResult

SCHEMA_VERSION = "1"
RECORD_KIND = "execution"


@dataclass(frozen=True)
class ExecutionRecord:
    record_id: str
    schema_version: str
    record_kind: str
    decision_record_id: str
    request_fingerprint: str
    task_scope_id: str | None
    decision_outcome: str
    invoked: bool
    status: str | None
    tool: str | None
    path: str | None
    detail: str | None
    content_hash: str | None
    size: int | None

    def content(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "record_kind": self.record_kind,
            "decision_record_id": self.decision_record_id,
            "request_fingerprint": self.request_fingerprint,
            "task_scope_id": self.task_scope_id,
            "decision_outcome": self.decision_outcome,
            "execution": {
                "invoked": self.invoked,
                "status": self.status,
                "tool": self.tool,
                "path": self.path,
                "detail": self.detail,
                "content_hash": self.content_hash,
                "size": self.size,
            },
        }

    def canonical_bytes(self) -> bytes:
        return canonical_json(self.content()).encode("utf-8")


def build_execution_record(
    decision_record: EvidenceRecord,
    decision: PolicyDecision,
    execution: ExecutionResult | None,
) -> ExecutionRecord:
    """Bind one execution outcome to its decision record, or fail closed.

    The decision must be the decision the record records: the fingerprint
    recomputed from the record's stored projection must match the
    decision's fingerprint. An execution result is present exactly when
    the decision allowed execution.
    """
    projection = decision_record.content()["request"]
    if not isinstance(projection, dict):
        raise ValueError("decision record does not carry a request projection")
    if build_record(ToolCallRequest.from_dict(projection), decision) != decision_record:
        raise ValueError("decision does not match the parent evidence record")
    if decision.outcome is DecisionOutcome.ALLOW and execution is None:
        raise ValueError("an allowed decision with no execution result cannot be recorded")
    if decision.outcome is not DecisionOutcome.ALLOW and execution is not None:
        raise ValueError("a decision that did not allow execution has no execution result")
    if execution is not None and execution.decision != decision:
        raise ValueError("execution result belongs to a different decision")
    if execution is not None and execution.tool != decision_record.tool:
        raise ValueError("execution result tool does not match the decision record")

    def make(record_id: str) -> ExecutionRecord:
        return ExecutionRecord(
            record_id=record_id,
            schema_version=SCHEMA_VERSION,
            record_kind=RECORD_KIND,
            decision_record_id=decision_record.record_id,
            request_fingerprint=decision.request_fingerprint,
            task_scope_id=decision.task_scope_id,
            decision_outcome=decision.outcome.value,
            invoked=execution is not None,
            status=execution.status.value if execution is not None else None,
            tool=execution.tool if execution is not None else None,
            path=execution.path if execution is not None else None,
            detail=execution.detail if execution is not None else None,
            content_hash=execution.content_hash if execution is not None else None,
            size=execution.size if execution is not None else None,
        )

    probe = make("")
    record_id = "sha256:" + hashlib.sha256(probe.canonical_bytes()).hexdigest()
    return make(record_id)


@dataclass(frozen=True)
class ExecutionPersistence:
    record: ExecutionRecord
    put: PutResult


def record_execution(
    store: EvidenceStore,
    decision_record: EvidenceRecord,
    decision: PolicyDecision,
    execution: ExecutionResult | None,
) -> ExecutionPersistence:
    """Construct the execution record and persist it through the store.

    The put outcome is returned alongside the record: on a storage failure
    the execution stands and the record exists as a value, but nothing
    claims it was committed — and nothing claims the execution was
    rolled back (ADR-0012 §8).
    """
    record = build_execution_record(decision_record, decision, execution)
    return ExecutionPersistence(record=record, put=store.put(record))
