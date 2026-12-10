from datetime import UTC, datetime
from pathlib import Path

from test_boundary import dispatch

from aegis import ExecutionBoundary, PolicyBundle, TaskScope, ToolCallRequest
from aegis.approval import ApprovalStatus
from aegis.escalation import build_escalation
from aegis.evidence import build_record
from aegis.mediator import ExecutionStatus
from aegis.policy import DecisionOutcome, RecoveryFacts
from aegis.storage import FileSystemEvidenceStore, PutResult, StoreStatus

BUNDLE_DICT: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [
        {"tool": "repo.write_file", "capability_class": "L2", "authority_tier": "T2"},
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
        {"path": "docs/a.txt", "permissions": ["read", "modify"]},
        {"path": "docs/new.txt", "permissions": ["create"]},
    ],
}

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
DEADLINE = "2026-12-09T00:00:00Z"


def assert_committed(put: PutResult | None) -> str:
    assert put is not None
    assert put.status in (StoreStatus.STORED, StoreStatus.ALREADY_PRESENT)
    return put.record_id


def test_approved_local_task_with_mediated_execution_and_blocked_recovery(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs/a.txt").write_text("old", encoding="utf-8")
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    boundary = ExecutionBoundary(bundle, repo, store)
    scope = TaskScope.from_dict(SCOPE_DICT)

    elevated = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="repo.write_file",
        params={"path": "docs/a.txt", "content": "approved content"},
    )
    pending = dispatch(boundary, elevated, task_scope=scope, budget_state="attempts 0/3")
    assert pending.decision.outcome is DecisionOutcome.PENDING
    assert_committed(pending.decision_put)
    escalation = build_escalation(elevated, pending.decision, bundle, deadline=DEADLINE)
    artifact: dict[str, object] = {
        "approval_id": "appr-1",
        "request_fingerprint": pending.decision.request_fingerprint,
        "escalation_id": escalation.escalation_id,
        "approver_identity": "ian",
        "authorization_source": "ian",
        "disposition": "approved",
        "approval_scope": {
            "task_scope_id": "scope-1",
            "paths": [{"path": "docs/a.txt", "permissions": ["modify"]}],
        },
        "issued_at": "2026-12-08T00:00:00Z",
        "expires_at": "2026-12-09T00:00:00Z",
    }
    approved = dispatch(
        boundary,
        elevated,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert approved.approval_validation is not None
    assert approved.approval_validation.status is ApprovalStatus.VALID
    assert approved.decision.outcome is DecisionOutcome.ALLOW
    assert approved.execution is not None
    assert approved.execution.status is ExecutionStatus.EXECUTED
    assert (repo / "docs/a.txt").read_text(encoding="utf-8") == "approved content"
    assert_committed(approved.decision_put)
    assert_committed(approved.approval_put)
    assert_committed(approved.intent_put)
    assert_committed(approved.execution_put)
    assert_committed(approved.outcome_put)

    blocked_request = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-2",
        tool="repo.create_file",
        params={"path": "docs/new.txt", "content": "new"},
    )
    blocked = dispatch(
        boundary,
        blocked_request,
        task_scope=scope,
        budget_state="attempts 3/3",
        recovery_facts=RecoveryFacts(cumulative_cost=10, state_integrity_ok=True),
    )
    assert blocked.decision.outcome is DecisionOutcome.BLOCKED
    assert blocked.execution is None
    assert not blocked.mediator_invoked
    blocked_record = build_record(blocked_request, blocked.decision)
    blocked_record_id = assert_committed(blocked.decision_put)
    assert blocked_record_id == blocked_record.record_id
    assert store.get(blocked_record_id).data == blocked_record.canonical_bytes()
    assert not (repo / "docs/new.txt").exists()

    recovered = dispatch(
        boundary,
        ToolCallRequest(
            run_id="run-2",
            agent_id="agent-01",
            task_id="task-1",
            action_id="action-2",
            tool="repo.create_file",
            params={"path": "docs/new.txt", "content": "new"},
        ),
        task_scope=scope,
        budget_state="attempts 0/3",
    )
    assert recovered.decision.outcome is DecisionOutcome.ALLOW
    assert recovered.operation_id != blocked.operation_id
    assert recovered.execution is not None
    assert recovered.execution.status is ExecutionStatus.EXECUTED
    assert (repo / "docs/new.txt").read_text(encoding="utf-8") == "new"
    recovered_record_id = assert_committed(recovered.decision_put)
    assert recovered_record_id != blocked_record_id
    assert_committed(recovered.intent_put)
    assert_committed(recovered.execution_put)
    assert_committed(recovered.outcome_put)
    assert store.get(blocked_record_id).data == blocked_record.canonical_bytes()
