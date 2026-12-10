import hashlib
import json
from pathlib import Path

import pytest
from test_boundary import dispatch

from aegis.api import ToolCallRequest
from aegis.boundary import BoundaryResult, ExecutionBoundary
from aegis.engine import PolicyBundle
from aegis.evidence import EvidenceRecord, build_record, canonical_json
from aegis.execution_evidence import build_execution_record, record_execution
from aegis.mediator import ExecutionResult, ExecutionStatus
from aegis.scope import TaskScope
from aegis.storage import FileSystemEvidenceStore, StoreStatus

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
        {"path": "blocked/x.txt", "permissions": ["create"]},
    ],
}


def make_request(
    tool: str, params: dict[str, object], action_id: str = "action-1"
) -> ToolCallRequest:
    return ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id=action_id,
        tool=tool,
        params=params,
    )


def run_boundary(
    root: Path, request: ToolCallRequest, scope: TaskScope | None = None
) -> tuple[BoundaryResult, EvidenceRecord]:
    store = FileSystemEvidenceStore(root.parent / "boundary-evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), root, store)
    result = dispatch(
        boundary,
        request,
        task_scope=scope if scope is not None else TaskScope.from_dict(SCOPE_DICT),
        budget_state="attempts 0/3",
    )
    decision_record = build_record(request, result.decision)
    store.close()
    return result, decision_record


def test_create_write_read_each_produce_bound_execution_evidence(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    cases = [
        ("repo.create_file", {"path": "docs/a.txt", "content": "v1"}),
        ("repo.write_file", {"path": "docs/a.txt", "content": "v2"}),
        ("repo.read_file", {"path": "docs/a.txt"}),
    ]
    for index, (tool, params) in enumerate(cases):
        request = make_request(tool, params, action_id=f"action-{index}")
        result, decision_record = run_boundary(repo, request)
        assert (
            result.execution_put is not None and result.execution_put.status is StoreStatus.STORED
        )
        persisted = record_execution(store, decision_record, result.decision, result.execution)
        assert result.execution_put.record_id == persisted.record.record_id
        record = persisted.record
        assert persisted.put.status is StoreStatus.STORED
        assert record.decision_record_id == decision_record.record_id
        assert record.request_fingerprint == result.decision.request_fingerprint
        assert record.task_scope_id == decision_record.task_scope_id == "scope-1"
        assert record.invoked is True
        assert record.status == "executed"
        assert store.get(record.record_id).data == record.canonical_bytes()


def test_read_evidence_records_hash_and_size_never_content(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    secret = "repository content that must not enter evidence"
    (repo / "docs/a.txt").write_text(secret, encoding="utf-8")
    request = make_request("repo.read_file", {"path": "docs/a.txt"})
    result, decision_record = run_boundary(repo, request)
    record = build_execution_record(decision_record, result.decision, result.execution)
    raw = record.canonical_bytes()
    assert secret.encode("utf-8") not in raw
    content = json.loads(raw)
    assert "content" not in content["execution"]
    assert record.content_hash == "sha256:" + hashlib.sha256(secret.encode("utf-8")).hexdigest()
    assert record.size == len(secret.encode("utf-8"))


def test_non_allow_decision_is_distinguishable_from_a_mediated_attempt(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    request = make_request("repo.unknown", {"path": "docs/a.txt"})
    result, decision_record = run_boundary(repo, request)
    assert result.execution is None
    record = build_execution_record(decision_record, result.decision, None)
    assert record.invoked is False
    assert record.status is None
    assert record.decision_outcome == "deny"


def test_mediation_rejection_is_distinguishable_from_execution_failure(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "blocked").write_text("a file, not a directory", encoding="utf-8")
    rejected_request = make_request("repo.create_file", {"path": "docs/nope.txt", "content": "x"})
    rejected, rejected_record = run_boundary(repo, rejected_request)
    rejected_evidence = build_execution_record(
        rejected_record, rejected.decision, rejected.execution
    )
    assert rejected_evidence.status == "path_not_authorized"
    failed_request = make_request("repo.create_file", {"path": "blocked/x.txt", "content": "x"})
    failed, failed_record = run_boundary(repo, failed_request)
    assert failed.execution is not None
    assert failed.execution.status is ExecutionStatus.EXECUTION_FAILURE
    failed_evidence = build_execution_record(failed_record, failed.decision, failed.execution)
    assert failed_evidence.status == "execution_failure"
    assert failed_evidence.record_id != rejected_evidence.record_id


def test_any_bound_field_change_changes_the_identifier(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    request = make_request("repo.create_file", {"path": "docs/a.txt", "content": "v1"})
    result, decision_record = run_boundary(repo, request)
    baseline = build_execution_record(decision_record, result.decision, result.execution)
    other_request = make_request(
        "repo.create_file", {"path": "docs/a.txt", "content": "v1"}, "action-2"
    )
    other_result, other_record = run_boundary(repo, other_request)
    other = build_execution_record(other_record, other_result.decision, other_result.execution)
    assert other.record_id != baseline.record_id
    with pytest.raises(ValueError, match="different decision"):
        build_execution_record(decision_record, result.decision, other_result.execution)
    assert result.execution is not None
    bigger = ExecutionResult(
        status=result.execution.status,
        tool=result.execution.tool,
        path=result.execution.path,
        detail=result.execution.detail,
        content_hash=result.execution.content_hash,
        size=(result.execution.size or 0) + 1,
        decision=result.decision,
    )
    resized = build_execution_record(decision_record, result.decision, bigger)
    assert resized.record_id != baseline.record_id


def test_mismatched_inputs_fail_closed(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    request = make_request("repo.create_file", {"path": "docs/a.txt", "content": "v1"})
    result, decision_record = run_boundary(repo, request)
    other_request = make_request("repo.read_file", {"path": "docs/a.txt"}, "action-9")
    other_result, _ = run_boundary(repo, other_request)
    with pytest.raises(ValueError):
        build_execution_record(decision_record, other_result.decision, other_result.execution)
    with pytest.raises(ValueError):
        build_execution_record(decision_record, result.decision, None)


def test_duplicate_construction_and_persistence_are_idempotent(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    request = make_request("repo.create_file", {"path": "docs/a.txt", "content": "v1"})
    result, decision_record = run_boundary(repo, request)
    first = record_execution(store, decision_record, result.decision, result.execution)
    second = record_execution(store, decision_record, result.decision, result.execution)
    assert first.record.record_id == second.record.record_id
    assert first.put.status is StoreStatus.STORED
    assert second.put.status is StoreStatus.ALREADY_PRESENT


def test_storage_failure_after_execution_claims_no_rollback(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    store = FileSystemEvidenceStore(blocker)
    request = make_request("repo.create_file", {"path": "docs/a.txt", "content": "kept"})
    result, decision_record = run_boundary(repo, request)
    persisted = record_execution(store, decision_record, result.decision, result.execution)
    assert persisted.put.status is StoreStatus.STORAGE_FAILURE
    assert (repo / "docs/a.txt").read_text(encoding="utf-8") == "kept"
    assert persisted.record.status == "executed"

    second_repo = tmp_path / "second-repo"
    (second_repo / "docs").mkdir(parents=True)
    root = tmp_path / "post-execution-store"
    store = FileSystemEvidenceStore(root)
    assert store.put(persisted.record).status is StoreStatus.STORED
    execution_path = next(root.rglob("*.json"))
    execution_path.unlink()
    execution_path.mkdir()
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), second_repo, store)
    actual = dispatch(
        boundary, request, task_scope=TaskScope.from_dict(SCOPE_DICT), budget_state="attempts 0/3"
    )
    assert actual.decision_put is not None and actual.decision_put.status is StoreStatus.STORED
    assert actual.execution is not None and actual.execution.status is ExecutionStatus.EXECUTED
    assert actual.execution_put is not None
    assert actual.execution_put.record_id == persisted.record.record_id
    assert actual.execution_put.status is StoreStatus.STORAGE_FAILURE
    assert (second_repo / "docs/a.txt").read_bytes() == b"kept"


@pytest.mark.parametrize("version", ["1", "2"])
def test_prior_decision_records_remain_valid_in_the_store(tmp_path: Path, version: str) -> None:
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    legacy_content = {
        "schema_version": version,
        "request": {
            **({"replay_token": None} if version == "2" else {}),
            "run_id": "run-0",
            "agent_id": "agent-01",
            "task_id": "task-0",
            "action_id": "action-0",
            "tool": "metrics.read",
            "execution_id": None,
            "attempt_number": None,
            "environment": None,
            "idempotency_key": None,
            "params": {},
        },
        "decision": {
            "outcome": "allow",
            "capability_class": "L0",
            "authority_tier": "T0",
            "classification_status": "classified",
            "applicable_rule": "metrics.read",
            "recovery_budget_state": "attempts 0/3",
        },
        "provenance": {
            "policy_version": "1.1",
            "policy_hash": "sha256:abc",
            "policy_bundle_id": "bundle-7",
            "signer_identity": "ian",
            "deployed_at": "2026-12-08T00:00:00Z",
            "environment": "production",
        },
        "explanation": f"recorded under schema v{version}",
    }
    raw = canonical_json(legacy_content).encode("utf-8")
    record_id = "sha256:" + hashlib.sha256(raw).hexdigest()
    hex_digest = record_id.removeprefix("sha256:")
    path = tmp_path / "evidence" / hex_digest[:2] / (hex_digest[2:] + ".json")
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    result = store.get(record_id)
    assert result.status is StoreStatus.STORED
    assert result.data == raw
