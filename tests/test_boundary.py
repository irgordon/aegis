import json
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier, Event, Lock
from typing import Unpack

import pytest

from aegis import ExecutionBoundary, PolicyBundle, TaskScope, ToolCallRequest
from aegis.boundary import AuthorityInputs, BoundaryResult
from aegis.engine import evaluate
from aegis.evidence import build_record
from aegis.mediator import ExecutionStatus, RepositoryMediator
from aegis.operation_provider import Completion, OperationIntent, OperationProof
from aegis.policy import DecisionOutcome, RecoveryFacts
from aegis.storage import FileSystemEvidenceStore, PutResult, StoredRecord, StoreStatus

BUNDLE_DICT: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [
        {"tool": "repo.read_file", "capability_class": "L0", "authority_tier": "T0"},
        {"tool": "repo.write_file", "capability_class": "L1", "authority_tier": "T1"},
        {"tool": "repo.create_file", "capability_class": "L1", "authority_tier": "T1"},
        {"tool": "repo.delete_file", "capability_class": "L2", "authority_tier": "T2"},
    ],
    "recovery_budget": {
        "max_cumulative_cost": 10.0,
        "max_elapsed_seconds": 300.0,
        "max_attempts_per_error_signature": 3,
        "required_meaningful_progress": "state or evidence must change",
        "state_integrity_requirement": "completion status must be known",
        "duplicate_side_effect_risk": "operation is idempotent",
        "is_idempotent": True,
    },
}

SCOPE_DICT: dict[str, object] = {
    "scope_id": "scope-1",
    "task_id": "task-1",
    "authorization_source": "ian",
    "paths": [
        {"path": "docs/a.txt", "permissions": ["read", "create", "modify"]},
        {"path": "docs/new.txt", "permissions": ["create"]},
    ],
}


def dispatch(
    boundary: ExecutionBoundary, request: ToolCallRequest, **inputs: Unpack[AuthorityInputs]
) -> BoundaryResult:
    operation_id = boundary.prepare(request, **inputs)
    return boundary.execute(request, operation_id=operation_id, **inputs)


def make_boundary(root: Path) -> ExecutionBoundary:
    return ExecutionBoundary(
        PolicyBundle.from_dict(BUNDLE_DICT),
        root,
        FileSystemEvidenceStore(root.with_name(root.name + "-evidence")),
    )


def make_scope() -> TaskScope:
    return TaskScope.from_dict(SCOPE_DICT)


def make_request(tool: str, params: dict[str, object]) -> ToolCallRequest:
    return ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool=tool,
        params=params,
    )


def test_omitted_active_bundle_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="^missing active bundle$"):
        ExecutionBoundary(
            repository_root=tmp_path, evidence_store=FileSystemEvidenceStore(tmp_path / "evidence")
        )


def test_none_active_bundle_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="^missing active bundle$"):
        ExecutionBoundary(None, tmp_path, FileSystemEvidenceStore(tmp_path / "evidence"))


def test_every_supported_operation_executes_through_the_boundary(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    boundary = make_boundary(tmp_path)
    scope = make_scope()
    create = make_request("repo.create_file", {"path": "docs/a.txt", "content": "v1"})
    created = dispatch(boundary, create, task_scope=scope, budget_state="attempts 0/3")
    assert created.decision.outcome is DecisionOutcome.ALLOW
    assert created.execution is not None
    assert created.execution.status is ExecutionStatus.EXECUTED
    write = make_request("repo.write_file", {"path": "docs/a.txt", "content": "v2"})
    written = dispatch(boundary, write, task_scope=scope, budget_state="attempts 0/3")
    assert written.execution is not None
    assert written.execution.status is ExecutionStatus.EXECUTED
    read = make_request("repo.read_file", {"path": "docs/a.txt"})
    read_result = dispatch(boundary, read, task_scope=scope, budget_state="attempts 0/3")
    assert read_result.execution is not None
    assert read_result.execution.content == "v2"
    assert read_result.decision.request_fingerprint


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        pytest.param(
            RecoveryFacts(cumulative_cost=10, state_integrity_ok=True),
            DecisionOutcome.BLOCKED,
            id="cost-at-limit",
        ),
        pytest.param(
            RecoveryFacts(elapsed_seconds=300, state_integrity_ok=True),
            DecisionOutcome.BLOCKED,
            id="elapsed-at-limit",
        ),
        pytest.param(
            RecoveryFacts(attempts_for_signature=3, state_integrity_ok=True),
            DecisionOutcome.BLOCKED,
            id="signature-at-limit",
        ),
        pytest.param(
            RecoveryFacts(
                attempts_for_signature=1, meaningful_progress=False, state_integrity_ok=True
            ),
            DecisionOutcome.BLOCKED,
            id="no-progress-after-attempt",
        ),
        pytest.param(
            RecoveryFacts(state_integrity_ok=False), DecisionOutcome.BLOCKED, id="integrity-failed"
        ),
        pytest.param(
            RecoveryFacts(duplicate_side_effect_risk=True, state_integrity_ok=True),
            DecisionOutcome.BLOCKED,
            id="duplicate-risk",
        ),
        pytest.param(
            RecoveryFacts(
                cumulative_cost=9,
                elapsed_seconds=299,
                attempts_for_signature=2,
                meaningful_progress=True,
                state_integrity_ok=True,
                duplicate_side_effect_risk=False,
            ),
            DecisionOutcome.ALLOW,
            id="below-all-limits",
        ),
    ],
)
def test_budget_from_recovery_observations(
    tmp_path: Path, facts: RecoveryFacts, expected: DecisionOutcome
) -> None:
    (tmp_path / "docs").mkdir()
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "new"})
    result = dispatch(
        make_boundary(tmp_path),
        request,
        task_scope=make_scope(),
        budget_state="s",
        recovery_facts=facts,
    )
    assert result.decision.outcome is expected
    assert result.mediator_invoked == (expected is DecisionOutcome.ALLOW)
    assert (tmp_path / "docs/new.txt").exists() == result.mediator_invoked


def test_missing_recovery_observations_require_known_integrity(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    boundary = make_boundary(tmp_path)
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "new"})
    blocked = dispatch(
        boundary, request, task_scope=make_scope(), budget_state="s", recovery_facts=RecoveryFacts()
    )
    assert blocked.decision.outcome is DecisionOutcome.BLOCKED and not blocked.mediator_invoked
    assert blocked.operation_id is not None
    retry = boundary.retry(
        request, operation_id=blocked.operation_id, task_scope=make_scope(), budget_state="s"
    )
    assert retry.decision == blocked.decision and not retry.mediator_invoked
    allowed = dispatch(
        boundary,
        request,
        task_scope=make_scope(),
        budget_state="s",
        recovery_facts=RecoveryFacts(state_integrity_ok=True),
    )
    assert allowed.decision.outcome is DecisionOutcome.ALLOW and allowed.mediator_invoked


@pytest.mark.parametrize("condition", ["missing", "unavailable", "conflicting", "identical"])
def test_direct_allow_requires_committed_decision(tmp_path: Path, condition: str) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    root = tmp_path / "evidence"
    store = FileSystemEvidenceStore(root)
    scope = make_scope()
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "new"})
    decision = evaluate(request, bundle, task_scope=scope, budget_state="s")
    parent = build_record(request, decision)
    if condition == "unavailable":
        root.write_bytes(b"occupied")
    elif condition in ("conflicting", "identical"):
        assert store.put(parent).status is StoreStatus.STORED
        if condition == "conflicting":
            next(root.rglob("*.json")).write_bytes(b"damaged")
    boundary = ExecutionBoundary(bundle, repo, None if condition == "missing" else store)
    result = dispatch(boundary, request, task_scope=scope, budget_state="s")
    assert result.decision == decision
    assert result.decision_put is not None
    assert result.decision_put.record_id == parent.record_id
    assert result.approval_put is None
    target = repo / "docs/new.txt"
    if condition == "identical":
        assert result.decision_put.status is StoreStatus.ALREADY_PRESENT
        assert result.execution is not None and result.execution.status is ExecutionStatus.EXECUTED
        assert (
            result.execution_put is not None and result.execution_put.status is StoreStatus.STORED
        )
        assert target.read_bytes() == b"new"
    else:
        expected = (
            StoreStatus.INTEGRITY_CONFLICT
            if condition == "conflicting"
            else StoreStatus.STORAGE_FAILURE
        )
        assert result.decision_put.status is expected
        assert result.execution is None
        assert result.execution_put is None
        assert not target.exists()


def test_store_receipt_must_name_the_expected_record(tmp_path: Path) -> None:
    class WrongReceiptStore(FileSystemEvidenceStore):
        def put(self, record: StoredRecord) -> PutResult:
            receipt = super().put(record)
            return PutResult(receipt.status, "wrong-id")

    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "new"})
    boundary = ExecutionBoundary(
        PolicyBundle.from_dict(BUNDLE_DICT), repo, WrongReceiptStore(tmp_path / "evidence")
    )
    result = dispatch(boundary, request, task_scope=make_scope(), budget_state="s")
    assert result.decision_put is not None
    assert result.decision_put.status is StoreStatus.INTEGRITY_CONFLICT
    assert result.decision_put.record_id == build_record(request, result.decision).record_id
    assert result.execution is None
    assert not (repo / "docs/new.txt").exists()


def test_denied_and_pending_requests_never_reach_execution(tmp_path: Path) -> None:
    boundary = make_boundary(tmp_path)
    scope = make_scope()
    unknown = make_request("repo.unlink", {"path": "docs/a.txt"})
    denied = dispatch(boundary, unknown, task_scope=scope, budget_state="s")
    assert denied.decision.outcome is DecisionOutcome.DENY
    assert denied.execution is None
    pending_request = make_request("repo.delete_file", {"path": "docs/a.txt"})
    pending = dispatch(boundary, pending_request, task_scope=scope, budget_state="s")
    assert pending.decision.outcome is DecisionOutcome.PENDING
    assert pending.execution is None


def test_blocked_decision_is_persisted(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), repo, store)
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "new"})
    result = dispatch(
        boundary,
        request,
        task_scope=make_scope(),
        budget_state="s",
        recovery_facts=RecoveryFacts(cumulative_cost=10, state_integrity_ok=True),
    )
    assert result.decision.outcome is DecisionOutcome.BLOCKED
    assert result.decision_put is not None
    assert result.decision_put.status is StoreStatus.STORED
    record = build_record(request, result.decision)
    assert result.decision_put.record_id == record.record_id
    stored = store.get(record.record_id)
    assert stored.status is StoreStatus.STORED
    assert stored.data == record.canonical_bytes()
    assert result.execution is None
    assert not (repo / "docs/new.txt").exists()


def test_denied_decision_is_persisted(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), tmp_path, store)
    request = make_request("repo.unlink", {"path": "docs/a.txt"})
    result = dispatch(boundary, request, task_scope=make_scope(), budget_state="s")
    assert result.decision.outcome is DecisionOutcome.DENY
    assert result.decision_put is not None
    assert result.decision_put.status is StoreStatus.STORED
    assert store.get(result.decision_put.record_id).data is not None
    assert result.execution is None


def test_pending_decision_without_approval_attempt_is_persisted(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), tmp_path, store)
    request = make_request("repo.delete_file", {"path": "docs/a.txt"})
    result = dispatch(boundary, request, task_scope=make_scope(), budget_state="s")
    assert result.decision.outcome is DecisionOutcome.PENDING
    assert result.decision_put is not None
    assert result.decision_put.status is StoreStatus.STORED
    assert store.get(result.decision_put.record_id).data is not None
    assert result.execution is None


def test_non_allow_decision_write_failure_returns_decision_with_receipt(
    tmp_path: Path,
) -> None:
    root = tmp_path / "evidence"
    root.write_bytes(b"occupied")
    store = FileSystemEvidenceStore(root)
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), tmp_path, store)
    request = make_request("repo.unlink", {"path": "docs/a.txt"})
    result = dispatch(boundary, request, task_scope=make_scope(), budget_state="s")
    assert result.decision.outcome is DecisionOutcome.DENY
    assert result.decision_put is not None
    assert result.decision_put.status is StoreStatus.STORAGE_FAILURE
    assert result.execution is None


def test_blocked_run_recovers_through_a_fresh_run(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), repo, store)
    scope = make_scope()
    first_request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "new"})
    blocked = dispatch(
        boundary,
        first_request,
        task_scope=scope,
        budget_state="s",
        recovery_facts=RecoveryFacts(cumulative_cost=10, state_integrity_ok=True),
    )
    assert blocked.decision.outcome is DecisionOutcome.BLOCKED
    assert blocked.decision_put is not None
    assert blocked.decision_put.status is StoreStatus.STORED
    blocked_record_id = blocked.decision_put.record_id
    assert store.get(blocked_record_id).data is not None
    assert not (repo / "docs/new.txt").exists()
    second_request = ToolCallRequest(
        run_id="run-2",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="repo.create_file",
        params={"path": "docs/new.txt", "content": "new"},
    )
    recovered = dispatch(boundary, second_request, task_scope=scope, budget_state="s")
    assert recovered.decision.outcome is DecisionOutcome.ALLOW
    assert recovered.operation_id != blocked.operation_id
    assert recovered.decision_put is not None
    assert recovered.decision_put.record_id != blocked_record_id
    assert recovered.execution is not None
    assert recovered.execution.status is ExecutionStatus.EXECUTED
    assert (repo / "docs/new.txt").read_bytes() == b"new"
    assert store.get(blocked_record_id).data is not None


def test_missing_scope_fails_before_execution(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    boundary = make_boundary(tmp_path)
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "x"})
    result = dispatch(boundary, request, budget_state="s")
    assert result.decision.outcome is DecisionOutcome.ALLOW
    assert result.execution is not None
    assert result.execution.status is ExecutionStatus.SCOPE_MISSING
    assert not (tmp_path / "docs/new.txt").exists()


def test_insufficient_scope_fails_before_execution(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    boundary = make_boundary(tmp_path)
    request = make_request("repo.create_file", {"path": "docs/other.txt", "content": "x"})
    result = dispatch(boundary, request, task_scope=make_scope(), budget_state="s")
    assert result.execution is not None
    assert result.execution.status is ExecutionStatus.PATH_NOT_AUTHORIZED
    assert not (tmp_path / "docs/other.txt").exists()


def test_traversal_fails_through_the_boundary(tmp_path: Path) -> None:
    boundary = make_boundary(tmp_path)
    request = make_request("repo.read_file", {"path": "../outside.txt"})
    result = dispatch(boundary, request, task_scope=make_scope(), budget_state="s")
    assert result.execution is not None
    assert result.execution.status is ExecutionStatus.PATH_INVALID


def test_symlink_escape_fails_through_the_boundary(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "repo"
    root.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation unavailable")
    scope = TaskScope.from_dict(
        dict(SCOPE_DICT, paths=[{"path": "link/evil.txt", "permissions": ["create"]}])
    )
    boundary = make_boundary(root)
    request = make_request("repo.create_file", {"path": "link/evil.txt", "content": "x"})
    result = dispatch(boundary, request, task_scope=scope, budget_state="s")
    assert result.execution is not None
    assert result.execution.status is ExecutionStatus.CONTAINMENT_VIOLATION
    assert not (outside / "evil.txt").exists()


class ControlledProvider:
    def __init__(self) -> None:
        self.proof: OperationProof | None = None
        self.claims: list[tuple[str, bool]] = []
        self.queries: list[str] = []
        self.available = True
        self.active: set[str] = set()

    def lookup(self, intent: OperationIntent) -> OperationProof:
        self.queries.append(intent.operation_id)
        return self.proof or OperationProof(intent.operation_id, Completion.UNKNOWN)

    @contextmanager
    def claim(
        self, intent: OperationIntent, *, request: ToolCallRequest, retry: bool
    ) -> Iterator[bool]:
        op = intent.operation_id
        self.claims.append((op, retry))
        if not self.available:
            raise OSError("provider unavailable")
        if op in self.active or (
            retry
            and (
                self.proof is None
                or self.proof.operation_id != op
                or self.proof.completion is not Completion.NO_EXECUTION
                or not self.proof.executor_stopped
                or (request.tool == "repo.write_file" and not self.proof.precondition_holds)
            )
        ):
            yield False
            return
        self.active.add(op)
        try:
            yield True
        finally:
            self.active.remove(op)


def operation_setup(tmp_path: Path, tool: str, provider: ControlledProvider | None = None):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    target = repo / "docs/a.txt"
    if tool != "repo.create_file":
        target.write_bytes(b"original")
    params = {"path": "docs/a.txt"}
    if tool != "repo.read_file":
        params["content"] = "updated"
    request = make_request(tool, params)
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(
        PolicyBundle.from_dict(BUNDLE_DICT), repo, store, provider=provider
    )
    inputs = dict(task_scope=make_scope(), budget_state="s")
    operation_id = boundary.prepare(request, **inputs)
    return boundary, request, dict(operation_id=operation_id, **inputs), target, store


@pytest.mark.parametrize("tool", ["repo.create_file", "repo.write_file", "repo.read_file"])
def test_ambiguous_attempt_reconciles_only_with_proof(tmp_path, monkeypatch, tool):
    provider = ControlledProvider()
    boundary, request, args, target, store = operation_setup(tmp_path, tool, provider)
    ids = []
    finished = []
    execute = RepositoryMediator.execute

    def commit_then_raise(mediator, request, decision, scope, *, operation_id):
        ids.append(operation_id)
        actual = execute(mediator, request, decision, scope, operation_id=operation_id)
        assert actual.status is ExecutionStatus.EXECUTED
        assert actual.operation_id == operation_id
        finished.append(actual)
        raise OSError("response lost")

    monkeypatch.setattr(RepositoryMediator, "execute", commit_then_raise)
    first = boundary.execute(request, **args)
    assert first.mediator_invoked and first.completion is Completion.UNKNOWN
    assert first.execution.status is ExecutionStatus.UNKNOWN
    intent = json.loads(store.get(first.intent_put.record_id).data)
    outcome = json.loads(store.get(first.outcome_put.record_id).data)
    assert intent["operation_id"] == outcome["operation_id"] == args["operation_id"]
    assert intent["decision_record_id"] == first.decision_put.record_id
    assert outcome["execution_record_id"] == first.execution_put.record_id
    assert provider.queries == ids == [args["operation_id"]]
    later = boundary.reconcile(request, **args)
    assert not later.mediator_invoked and later.completion is Completion.UNKNOWN
    target.write_bytes(b"intervening change")
    for call in (boundary.execute, boundary.retry):
        repeated = call(request, **args, recovery_facts=RecoveryFacts(state_integrity_ok=True))
        assert not repeated.mediator_invoked and repeated.completion is Completion.UNKNOWN
        assert target.read_bytes() == b"intervening change"

    committed = finished[0]
    provider.proof = OperationProof(
        args["operation_id"], Completion.COMMITTED, committed.content_hash, committed.size
    )
    recovered = boundary.reconcile(request, **args)
    assert recovered.completion is Completion.COMMITTED and not recovered.mediator_invoked
    assert recovered.execution.content is None
    assert (recovered.execution.content_hash, recovered.execution.size) == (
        committed.content_hash,
        committed.size,
    )
    assert provider.claims == [(args["operation_id"], False)]
    assert ids == [args["operation_id"]]


def test_explicit_modify_retry_needs_all_proofs(tmp_path, monkeypatch):
    provider = ControlledProvider()
    boundary, request, args, target, _ = operation_setup(tmp_path, "repo.write_file", provider)
    op = args["operation_id"]
    ids = []
    execute = RepositoryMediator.execute

    def fail_before_effect(mediator, request, decision, scope, *, operation_id):
        ids.append(operation_id)
        if len(ids) == 1:
            provider.proof = OperationProof(op, Completion.NO_EXECUTION, executor_stopped=True)
            raise OSError("stopped before opening target")
        return execute(mediator, request, decision, scope, operation_id=operation_id)

    monkeypatch.setattr(RepositoryMediator, "execute", fail_before_effect)
    first = boundary.execute(request, **args)
    assert first.mediator_invoked and first.completion is Completion.NO_EXECUTION
    assert target.read_bytes() == b"original"
    for proof in (
        OperationProof(op, Completion.UNKNOWN, executor_stopped=True, precondition_holds=True),
        OperationProof(op, Completion.NO_EXECUTION, precondition_holds=True),
        OperationProof(op, Completion.NO_EXECUTION, executor_stopped=True),
    ):
        provider.proof = proof
        refused = boundary.retry(
            request, **args, recovery_facts=RecoveryFacts(state_integrity_ok=True)
        )
        assert not refused.mediator_invoked and refused.completion is Completion.UNKNOWN
        assert target.read_bytes() == b"original"
    assert ids == [op]
    provider.proof = OperationProof(
        op, Completion.NO_EXECUTION, executor_stopped=True, precondition_holds=True
    )
    retry = boundary.retry(request, **args, recovery_facts=RecoveryFacts(state_integrity_ok=True))
    assert retry.completion is Completion.COMMITTED and retry.mediator_invoked
    assert ids == [op, op] and provider.claims == [(op, False), (op, True)]
    assert target.read_bytes() == b"updated"


def test_real_truncation_error_is_unknown(tmp_path, monkeypatch):
    provider = ControlledProvider()
    boundary, request, args, target, _ = operation_setup(tmp_path, "repo.write_file", provider)
    truncate = os.ftruncate

    def fail_after_truncate(fd, length):
        truncate(fd, length)
        raise OSError("unconfirmed write after truncation")

    monkeypatch.setattr(os, "ftruncate", fail_after_truncate)
    result = boundary.execute(request, **args)
    assert result.execution.status is ExecutionStatus.UNKNOWN
    assert result.mediator_invoked and result.completion is Completion.UNKNOWN
    assert target.read_bytes() == b""
    assert provider.queries == [args["operation_id"]]


def test_operation_id_required_and_bound(tmp_path):
    boundary, request, args, target, _ = operation_setup(tmp_path, "repo.create_file")
    other = make_boundary(tmp_path / "other-repo")
    for action in ("execute", "reconcile", "retry"):
        call = getattr(boundary, action)
        with pytest.raises(TypeError, match="operation_id"):
            call(request, task_scope=make_scope(), budget_state="s")
        with pytest.raises(ValueError, match="operation ID"):
            call(make_request(request.tool, dict(request.params, content="different")), **args)
        with pytest.raises(ValueError, match="operation ID"):
            call(request, **dict(args, budget_state="different"))
        with pytest.raises(ValueError, match="operation ID"):
            getattr(other, action)(request, **args)
    with pytest.raises(TypeError, match="operation_id"):
        RepositoryMediator(target.parent.parent).execute(
            request,
            evaluate(request, PolicyBundle.from_dict(BUNDLE_DICT), budget_state="s"),
            make_scope(),
        )
    assert not target.exists()


@pytest.mark.parametrize("condition", ["unavailable", "held", "degraded"])
def test_dispatch_requires_claim_except_in_serial_degraded_mode(tmp_path, condition):
    provider = None if condition == "degraded" else ControlledProvider()
    boundary, request, args, target, _ = operation_setup(tmp_path, "repo.create_file", provider)
    if provider:
        provider.available = condition != "unavailable"
        if condition == "held":
            provider.active.add(args["operation_id"])
    first = boundary.execute(request, **args)
    if not provider:
        assert first.mediator_invoked and first.completion is Completion.COMMITTED
        assert target.read_bytes() == b"updated"
        repeated = boundary.execute(request, **args)
        assert not repeated.mediator_invoked and repeated.completion is Completion.UNKNOWN
    else:
        assert not first.mediator_invoked and first.completion is Completion.UNKNOWN
        assert not target.exists()


def test_failed_intent_stops_before_dispatch(tmp_path, monkeypatch):
    boundary, request, args, target, store = operation_setup(tmp_path, "repo.create_file")
    put = store.put

    def reject_intent(record):
        if isinstance(record, OperationIntent):
            return PutResult(StoreStatus.STORAGE_FAILURE, record.record_id)
        return put(record)

    monkeypatch.setattr(store, "put", reject_intent)
    result = boundary.execute(request, **args)
    assert result.decision_put.status is StoreStatus.STORED
    assert result.intent_put.status is StoreStatus.STORAGE_FAILURE
    assert result.completion is Completion.UNKNOWN and not result.mediator_invoked
    assert result.execution is result.execution_put is result.outcome_put is None
    assert not target.exists()


def test_overlapping_dispatch_does_not_get_a_second_provider_claim(tmp_path, monkeypatch):
    provider = ControlledProvider()
    boundary, request, args, target, _ = operation_setup(tmp_path, "repo.create_file", provider)
    entered = Event()
    release = Event()
    execute = RepositoryMediator.execute

    def pause_in_mediator(mediator, request, decision, scope, *, operation_id):
        assert operation_id in provider.active
        entered.set()
        if not release.wait(5):
            raise TimeoutError("test caller did not release the original operation")
        return execute(mediator, request, decision, scope, operation_id=operation_id)

    monkeypatch.setattr(RepositoryMediator, "execute", pause_in_mediator)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(boundary.execute, request, **args)
        try:
            assert entered.wait(5)
            second = boundary.execute(request, **args)
            assert not second.mediator_invoked and second.completion is Completion.UNKNOWN
            assert not target.exists()
        finally:
            release.set()
        assert first.result().completion is Completion.COMMITTED
    assert provider.claims == [(args["operation_id"], False)]
    assert target.read_bytes() == b"updated"


def coordinate_publication(monkeypatch, armed_calls: int = 4) -> None:
    barrier = Barrier(2)
    lock = Lock()
    seen = 0
    publish = FileSystemEvidenceStore._publish

    def coordinated(self, path, data):
        nonlocal seen
        with lock:
            seen += 1
            armed = seen <= armed_calls
        if armed:
            barrier.wait(10)
        return publish(self, path, data)

    monkeypatch.setattr(FileSystemEvidenceStore, "_publish", coordinated)


def count_mediator_entries(monkeypatch) -> list[str]:
    entries: list[str] = []
    execute = RepositoryMediator.execute

    def counting(mediator, request, decision, scope, *, operation_id):
        entries.append(operation_id)
        return execute(mediator, request, decision, scope, operation_id=operation_id)

    monkeypatch.setattr(RepositoryMediator, "execute", counting)
    return entries


def test_simultaneous_provider_free_dispatch_invokes_mediator_once(tmp_path, monkeypatch):
    boundary, request, args, target, _store = operation_setup(tmp_path, "repo.create_file")
    entries = count_mediator_entries(monkeypatch)
    coordinate_publication(monkeypatch)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: boundary.execute(request, **args), range(2)))
    assert {result.completion for result in results} == {
        Completion.COMMITTED,
        Completion.UNKNOWN,
    }
    assert entries == [args["operation_id"]]
    unknown = next(result for result in results if result.completion is Completion.UNKNOWN)
    assert unknown.mediator_invoked is False
    assert target.read_bytes() == b"updated"


def test_simultaneous_dispatch_across_boundaries_sharing_one_store(tmp_path, monkeypatch):
    boundary, request, args, target, store = operation_setup(tmp_path, "repo.create_file")
    other = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), target.parent.parent, store)
    entries = count_mediator_entries(monkeypatch)
    coordinate_publication(monkeypatch)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(boundary.execute, request, **args)
        second = executor.submit(other.execute, request, **args)
        results = [first.result(), second.result()]
    assert {result.completion for result in results} == {
        Completion.COMMITTED,
        Completion.UNKNOWN,
    }
    assert entries == [args["operation_id"]]
    unknown = next(result for result in results if result.completion is Completion.UNKNOWN)
    assert unknown.mediator_invoked is False
    assert target.read_bytes() == b"updated"
