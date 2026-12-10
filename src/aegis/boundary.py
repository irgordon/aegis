"""The execution boundary: the single public path to the repository (ADR-0011).

An ExecutionBoundary owns its policy bundle and its RepositoryMediator.
Callers present a request and, where path authority is needed, the task
scope issued for it; the boundary evaluates the request with the decision
core and invokes the mediator only on an ALLOW decision. It reinterprets
nothing: policy outcomes come from aegis.engine, execution outcomes from
aegis.mediator, and the boundary itself performs no filesystem access.
"""

import hashlib
import json
from contextlib import nullcontext
from dataclasses import dataclass
from dataclasses import replace as update_result
from datetime import datetime
from pathlib import Path
from typing import Literal, NamedTuple, NotRequired, TypedDict, Unpack

from aegis.api import (
    MalformedRequestError,
    Status,
    ToolCallRequest,
    ToolCallResponse,
    authorization_projection,
)
from aegis.approval import (
    ApprovalArtifact,
    ApprovalRecord,
    ApprovalStatus,
    ApprovalValidation,
    build_approval_record,
    narrowed_scope,
    validate_approval,
)
from aegis.engine import PolicyBundle, evaluate
from aegis.escalation import AssembledEscalation
from aegis.evidence import EvidenceRecord, build_record, canonical_json
from aegis.execution_evidence import build_execution_record
from aegis.mediator import WRITE_TOOL, ExecutionResult, ExecutionStatus, RepositoryMediator
from aegis.operation_provider import (
    Completion,
    OperationIntent,
    OperationOutcome,
    OperationProof,
    OperationProvider,
)
from aegis.policy import DecisionOutcome, PolicyDecision, RecoveryFacts, derive_budget_exhausted
from aegis.scope import TaskScope
from aegis.storage import EvidenceStore, PutResult, StoredRecord, StoreStatus

_MISSING = sentinel("_MISSING")


class PreparedRequest(NamedTuple):
    request: ToolCallRequest
    operation_id: str


class DeniedRequest(NamedTuple):
    denial: ToolCallResponse
    evidence_put: PutResult


@dataclass(frozen=True)
class MalformedDenialRecord:
    field_path: str
    reason: str

    def canonical_bytes(self) -> bytes:
        return canonical_json(
            {
                "schema_version": "1",
                "record_kind": "malformed_request",
                "stage": "parse",
                "status": Status.DENIED.value,
                "field_path": self.field_path,
                "reason": self.reason,
            }
        ).encode("utf-8")

    @property
    def record_id(self) -> str:
        return "sha256:" + hashlib.sha256(self.canonical_bytes()).hexdigest()


class AuthorityInputs(TypedDict):
    budget_state: str
    task_scope: NotRequired[TaskScope | None]
    recovery_facts: NotRequired[RecoveryFacts | None]
    approval_data: NotRequired[object]
    escalation: NotRequired[AssembledEscalation | None]
    evaluation_time: NotRequired[datetime | None]
    revoked_approval_ids: NotRequired[frozenset[str]]


@dataclass(frozen=True)
class _Authorization:
    decision: PolicyDecision
    scope: TaskScope | None
    validation: ApprovalValidation | None = None
    approval: ApprovalRecord | None = None


@dataclass(frozen=True)
class BoundaryResult:
    decision: PolicyDecision
    execution: ExecutionResult | None
    approval_validation: ApprovalValidation | None = None
    decision_put: PutResult | None = None
    approval_put: PutResult | None = None
    execution_put: PutResult | None = None
    operation_id: str | None = None
    completion: Completion | None = None
    mediator_invoked: bool = False
    intent_put: PutResult | None = None
    outcome_put: PutResult | None = None


class ExecutionBoundary:
    """Coordinates decision and mediation for repository operations."""

    def __init__(
        self,
        bundle: PolicyBundle | None = None,
        repository_root: Path | _MISSING = _MISSING,
        evidence_store: EvidenceStore | None | _MISSING = _MISSING,
        *,
        provider: OperationProvider | None = None,
    ) -> None:
        if bundle is None:
            raise ValueError("missing active bundle")
        if repository_root is _MISSING:
            raise TypeError("missing required argument: 'repository_root'")
        if evidence_store is _MISSING:
            raise TypeError("missing required argument: 'evidence_store'")
        self._provider = provider
        self._store = evidence_store
        self._bundle = bundle
        self._mediator = RepositoryMediator(repository_root)

    def prepare_raw(
        self, data: object, **inputs: Unpack[AuthorityInputs]
    ) -> PreparedRequest | DeniedRequest:
        try:
            request = ToolCallRequest.from_dict(data)
        except MalformedRequestError as err:
            reason = str(err)
            denial = ToolCallResponse(status=Status.DENIED, reason=reason)
            return DeniedRequest(denial, self._put(MalformedDenialRecord(err.field_path, reason)))
        return PreparedRequest(request, self.prepare(request, **inputs))

    def prepare(self, request: ToolCallRequest, **inputs: Unpack[AuthorityInputs]) -> str:
        request = self._snapshot(request)
        auth = self._authorize(request, **inputs)
        parent = build_record(request, auth.decision)
        return OperationIntent.issue(
            self._mediator.repository,
            auth.decision.request_fingerprint,
            parent.record_id,
            auth.scope,
        )

    @staticmethod
    def _snapshot(request: ToolCallRequest) -> ToolCallRequest:
        projection = canonical_json(authorization_projection(request))
        return ToolCallRequest.from_dict(json.loads(projection))

    def execute(
        self, request: ToolCallRequest, *, operation_id: str, **inputs: Unpack[AuthorityInputs]
    ) -> BoundaryResult:
        return self._run("dispatch", request, operation_id, inputs)

    def reconcile(
        self, request: ToolCallRequest, *, operation_id: str, **inputs: Unpack[AuthorityInputs]
    ) -> BoundaryResult:
        return self._run("reconcile", request, operation_id, inputs)

    def retry(
        self, request: ToolCallRequest, *, operation_id: str, **inputs: Unpack[AuthorityInputs]
    ) -> BoundaryResult:
        if inputs.get("recovery_facts") is None:
            inputs["recovery_facts"] = RecoveryFacts()
        return self._run("retry", request, operation_id, inputs)

    def _authorize(
        self,
        request: ToolCallRequest,
        *,
        task_scope: TaskScope | None = None,
        budget_state: str,
        recovery_facts: RecoveryFacts | None = None,
        approval_data: object = None,
        escalation: AssembledEscalation | None = None,
        evaluation_time: datetime | None = None,
        revoked_approval_ids: frozenset[str] = frozenset(),
    ) -> _Authorization:
        bundle = self._bundle
        budget_exhausted = derive_budget_exhausted(bundle.recovery_budget, recovery_facts)
        decision = evaluate(
            request,
            bundle,
            budget_state=budget_state,
            budget_exhausted=budget_exhausted,
            task_scope=task_scope,
        )
        if decision.outcome is not DecisionOutcome.PENDING or approval_data is None:
            return _Authorization(decision, task_scope)
        if escalation is None or evaluation_time is None:
            validation = ApprovalValidation(ApprovalStatus.MALFORMED, None)
            return _Authorization(decision, task_scope, validation)
        try:
            artifact = ApprovalArtifact.for_validation(approval_data)
            validation = validate_approval(
                artifact,
                request=request,
                bundle=bundle,
                decision=decision,
                escalation=escalation,
                task_scope=task_scope,
                evaluation_time=evaluation_time,
                revoked_approval_ids=revoked_approval_ids,
            )
        except ValueError, TypeError:
            validation = ApprovalValidation(ApprovalStatus.MALFORMED, None)
            return _Authorization(decision, task_scope, validation)
        if not validation.is_fact:
            return _Authorization(decision, task_scope, validation)
        decision = evaluate(
            request,
            bundle,
            budget_state=budget_state,
            budget_exhausted=budget_exhausted,
            approved=True,
            task_scope=task_scope,
        )
        if decision.outcome is not DecisionOutcome.ALLOW:
            return _Authorization(decision, task_scope, validation)
        effective_scope = task_scope
        if task_scope is not None:
            effective_scope = narrowed_scope(task_scope, artifact)
        approval = build_approval_record(
            artifact,
            validation,
            decision=decision,
            evaluation_time=evaluation_time,
            reevaluation_outcome=decision.outcome.value,
        )
        return _Authorization(decision, effective_scope, validation, approval)

    def _put(self, record: StoredRecord) -> PutResult:
        expected = record.record_id
        if self._store is None:
            return PutResult(StoreStatus.STORAGE_FAILURE, expected, "missing evidence store")
        try:
            result = self._store.put(record)
        except Exception as err:
            return PutResult(StoreStatus.STORAGE_FAILURE, expected, f"{type(err).__name__}: {err}")
        if not isinstance(result, PutResult):
            return PutResult(StoreStatus.STORAGE_FAILURE, expected, "invalid store response")
        if result.record_id != expected:
            return PutResult(
                StoreStatus.INTEGRITY_CONFLICT, expected, "store returned a different ID"
            )
        return result

    def _lookup(self, intent: OperationIntent) -> OperationProof:
        if self._provider is not None:
            try:
                proof = self._provider.lookup(intent)
                if (
                    isinstance(proof, OperationProof)
                    and proof.operation_id == intent.operation_id
                    and isinstance(proof.completion, Completion)
                    and (
                        proof.completion is not Completion.NO_EXECUTION
                        or proof.executor_stopped is True
                    )
                ):
                    return proof
            except Exception:
                pass
        return OperationProof(intent.operation_id, Completion.UNKNOWN)

    @staticmethod
    def _recovered(
        request: ToolCallRequest, decision: PolicyDecision, proof: OperationProof
    ) -> ExecutionResult:
        statuses = {
            Completion.COMMITTED: ExecutionStatus.EXECUTED,
            Completion.NO_EXECUTION: ExecutionStatus.NO_EXECUTION,
            Completion.UNKNOWN: ExecutionStatus.UNKNOWN,
        }
        path = request.params.get("path")
        return ExecutionResult(
            status=statuses[proof.completion],
            operation_id=proof.operation_id,
            tool=request.tool,
            path=path if isinstance(path, str) else None,
            decision=decision,
            content_hash=proof.content_hash if proof.completion is Completion.COMMITTED else None,
            size=proof.size if proof.completion is Completion.COMMITTED else None,
        )

    def _run(
        self,
        mode: Literal["dispatch", "retry", "reconcile"],
        request: ToolCallRequest,
        operation_id: str,
        inputs: AuthorityInputs,
    ) -> BoundaryResult:
        request = self._snapshot(request)
        auth = self._authorize(request, **inputs)
        decision = auth.decision
        parent = build_record(request, decision)
        intent = OperationIntent.bind(
            operation_id,
            self._mediator.repository,
            decision.request_fingerprint,
            parent.record_id,
            auth.scope,
        )
        if decision.outcome is not DecisionOutcome.ALLOW:
            return BoundaryResult(
                decision,
                None,
                auth.validation,
                decision_put=self._put(parent),
                operation_id=operation_id,
            )
        if mode == "reconcile":
            proof = self._lookup(intent)
            return BoundaryResult(
                decision,
                self._recovered(request, decision, proof),
                auth.validation,
                operation_id=operation_id,
                completion=proof.completion,
            )
        return self._dispatch(request, auth, parent, intent, retry=mode == "retry")

    def _dispatch(
        self,
        request: ToolCallRequest,
        auth: _Authorization,
        parent: EvidenceRecord,
        intent: OperationIntent,
        *,
        retry: bool,
    ) -> BoundaryResult:
        decision = auth.decision
        accepted = (StoreStatus.STORED, StoreStatus.ALREADY_PRESENT)
        decision_put = self._put(parent)
        base = BoundaryResult(
            decision=decision,
            execution=None,
            approval_validation=auth.validation,
            decision_put=decision_put,
            operation_id=intent.operation_id,
        )
        if decision_put.status not in accepted:
            return update_result(base, completion=Completion.UNKNOWN)
        if auth.approval is not None:
            approval_put = self._put(auth.approval)
            base = update_result(base, approval_put=approval_put)
            if approval_put.status not in accepted:
                return update_result(base, completion=Completion.UNKNOWN)
        intent_put = self._put(intent)
        base = update_result(base, intent_put=intent_put)
        if intent_put.status not in accepted:
            return update_result(base, completion=Completion.UNKNOWN)

        if retry or intent_put.status is StoreStatus.ALREADY_PRESENT:
            proof = self._lookup(intent)
            can_retry = (
                retry
                and intent_put.status is StoreStatus.ALREADY_PRESENT
                and proof.completion is Completion.NO_EXECUTION
                and proof.executor_stopped is True
                and (request.tool != WRITE_TOOL or proof.precondition_holds is True)
            )
            if not can_retry:
                if retry and proof.completion is not Completion.COMMITTED:
                    proof = OperationProof(intent.operation_id, Completion.UNKNOWN)
                return update_result(
                    base,
                    execution=self._recovered(request, decision, proof),
                    completion=proof.completion,
                )

        invoked = False
        execution = None
        diagnostic = ""
        try:
            guard = (
                self._provider.claim(intent, request=request, retry=retry)
                if self._provider is not None
                else nullcontext(True)
            )
            with guard as granted:
                if granted is True:
                    invoked = True
                    returned = self._mediator.execute(
                        request, decision, auth.scope, operation_id=intent.operation_id
                    )
                    if (
                        isinstance(returned, ExecutionResult)
                        and returned.operation_id == intent.operation_id
                        and returned.decision == decision
                        and returned.tool == request.tool
                        and isinstance(returned.status, ExecutionStatus)
                    ):
                        execution = returned
                    else:
                        diagnostic = "mediator returned an unbound result"
        except Exception as err:
            diagnostic = f"{type(err).__name__}: {err}"

        if execution is None or execution.status is ExecutionStatus.UNKNOWN:
            proof = self._lookup(intent)
            if retry and not invoked and proof.completion is not Completion.COMMITTED:
                proof = OperationProof(intent.operation_id, Completion.UNKNOWN)
            completion = proof.completion
            if execution is None or completion is not Completion.UNKNOWN:
                execution = self._recovered(request, decision, proof)
                if completion is Completion.UNKNOWN and diagnostic:
                    execution = update_result(execution, detail=diagnostic)
        else:
            completion = (
                Completion.COMMITTED
                if execution.status is ExecutionStatus.EXECUTED
                else Completion.NO_EXECUTION
            )
        result = update_result(
            base, execution=execution, completion=completion, mediator_invoked=invoked
        )
        if not invoked:
            return result
        record = build_execution_record(parent, decision, execution)
        execution_put = self._put(record)
        outcome_put = None
        if execution_put.status in accepted:
            outcome_put = self._put(OperationOutcome(intent.operation_id, record.record_id))
        return update_result(result, execution_put=execution_put, outcome_put=outcome_put)
