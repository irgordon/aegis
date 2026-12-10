import copy
import pickle
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_boundary import dispatch

from aegis.api import ToolCallRequest
from aegis.approval import (
    ApprovalArtifact,
    ApprovalScope,
    ApprovalStatus,
    build_approval_record,
    record_approval,
    validate_approval,
)
from aegis.boundary import ExecutionBoundary
from aegis.engine import PolicyBundle, evaluate
from aegis.escalation import AssembledEscalation, build_escalation
from aegis.evidence import build_record
from aegis.execution_evidence import build_execution_record
from aegis.mediator import ExecutionStatus
from aegis.policy import DecisionOutcome, PolicyDecision
from aegis.scope import Permission, ScopedPath, TaskScope
from aegis.storage import FileSystemEvidenceStore, StoreStatus

BUNDLE_DICT: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [
        {"tool": "repo.write_file", "capability_class": "L2", "authority_tier": "T2"},
        {"tool": "repo.read_file", "capability_class": "L0", "authority_tier": "T0"},
        {"tool": "system.shutdown", "capability_class": "L3", "authority_tier": "T3"},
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
        {"path": "docs/b.txt", "permissions": ["read", "modify"]},
    ],
}

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
DEADLINE = "2026-12-09T00:00:00Z"


def write_request(
    path: str = "docs/a.txt", action_id: str = "action-1", replay_token: str | None = None
) -> ToolCallRequest:
    return ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id=action_id,
        tool="repo.write_file",
        params={"path": path, "content": "approved content"},
        replay_token=replay_token,
    )


def pending_setup(
    root: Path, request: ToolCallRequest
) -> tuple[PolicyBundle, TaskScope, ExecutionBoundary, PolicyDecision, AssembledEscalation]:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    boundary = ExecutionBoundary(
        bundle, root, FileSystemEvidenceStore(root.parent / "boundary-evidence")
    )
    result = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    assert result.decision.outcome is DecisionOutcome.PENDING
    escalation = build_escalation(request, result.decision, bundle, deadline=DEADLINE)
    return bundle, scope, boundary, result.decision, escalation


def artifact_for(
    decision: PolicyDecision, escalation: AssembledEscalation, **overrides: object
) -> dict[str, object]:
    artifact: dict[str, object] = {
        "approval_id": "appr-1",
        "request_fingerprint": decision.request_fingerprint,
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
    artifact.update(overrides)
    return artifact


def test_valid_approval_executes_only_what_was_approved(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs/a.txt").write_text("old", encoding="utf-8")
    (repo / "docs/b.txt").write_text("old", encoding="utf-8")
    request = write_request()
    _, _, boundary, decision, escalation = pending_setup(repo, request)
    result = dispatch(
        boundary,
        request,
        task_scope=TaskScope.from_dict(SCOPE_DICT),
        budget_state="attempts 0/3",
        approval_data=artifact_for(decision, escalation),
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.approval_validation is not None
    assert result.approval_validation.status is ApprovalStatus.VALID
    assert result.decision.outcome is DecisionOutcome.ALLOW
    assert result.execution is not None
    assert result.execution.status is ExecutionStatus.EXECUTED
    assert (repo / "docs/a.txt").read_text(encoding="utf-8") == "approved content"


@pytest.mark.parametrize("condition", ["unavailable", "conflicting", "identical"])
def test_elevated_allow_requires_committed_approval(tmp_path: Path, condition: str) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    target = repo / "docs/a.txt"
    target.write_bytes(b"original")
    request = write_request()
    bundle, scope, _, pending, escalation = pending_setup(repo, request)
    artifact = ApprovalArtifact.from_dict(artifact_for(pending, escalation))
    validation = validate_approval(
        artifact,
        request=request,
        bundle=bundle,
        decision=pending,
        escalation=escalation,
        task_scope=scope,
        evaluation_time=NOW,
    )
    approval = build_approval_record(
        artifact, validation, decision=pending, evaluation_time=NOW, reevaluation_outcome="allow"
    )
    root = tmp_path / "evidence"
    store = FileSystemEvidenceStore(root)
    assert store.put(approval).status is StoreStatus.STORED
    path = next(root.rglob("*.json"))
    if condition == "unavailable":
        path.unlink()
        path.mkdir()
    elif condition == "conflicting":
        path.write_bytes(b"damaged")
    result = dispatch(
        ExecutionBoundary(bundle, repo, store),
        request,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.decision.outcome is DecisionOutcome.ALLOW
    assert result.approval_validation == validation
    assert result.decision_put is not None and result.decision_put.status is StoreStatus.STORED
    parent = build_record(request, result.decision)
    assert store.get(result.decision_put.record_id).data == parent.canonical_bytes()
    assert result.approval_put is not None and result.approval_put.record_id == approval.record_id
    if condition == "identical":
        assert result.approval_put.status is StoreStatus.ALREADY_PRESENT
        assert result.execution is not None and result.execution.status is ExecutionStatus.EXECUTED
        assert target.read_bytes() == b"approved content"
    else:
        expected = (
            StoreStatus.INTEGRITY_CONFLICT
            if condition == "conflicting"
            else StoreStatus.STORAGE_FAILURE
        )
        assert result.approval_put.status is expected
        assert result.execution is None and result.execution_put is None
        assert target.read_bytes() == b"original"


def test_approval_narrower_than_task_scope_blocks_the_unapproved_path(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs/b.txt").write_text("old", encoding="utf-8")
    request = write_request(path="docs/b.txt")
    _, _, boundary, decision, escalation = pending_setup(repo, request)
    result = dispatch(
        boundary,
        request,
        task_scope=TaskScope.from_dict(SCOPE_DICT),
        budget_state="attempts 0/3",
        approval_data=artifact_for(decision, escalation),
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.approval_validation is not None
    assert result.approval_validation.status is ApprovalStatus.VALID
    assert result.execution is not None
    assert result.execution.status is ExecutionStatus.PATH_NOT_AUTHORIZED
    assert (repo / "docs/b.txt").read_text(encoding="utf-8") == "old"


def test_each_mismatch_fails_closed(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs/a.txt").write_text("old", encoding="utf-8")
    request = write_request()
    bundle, scope, boundary, decision, escalation = pending_setup(repo, request)

    def status_of(artifact: object, revoked: frozenset[str] = frozenset()) -> ApprovalStatus:
        validation = validate_approval(
            artifact,
            request=request,
            bundle=bundle,
            decision=decision,
            escalation=escalation,
            task_scope=scope,
            evaluation_time=NOW,
            revoked_approval_ids=revoked,
        )
        assert not validation.is_fact
        return validation.status

    base = artifact_for(decision, escalation)
    assert status_of({**base, "request_fingerprint": "sha256:" + "0" * 64}) is (
        ApprovalStatus.FINGERPRINT_MISMATCH
    )
    assert status_of({**base, "escalation_id": "sha256:" + "1" * 64}) is (
        ApprovalStatus.ESCALATION_MISMATCH
    )
    assert status_of({**base, "authorization_source": "mallory"}) is (
        ApprovalStatus.UNAUTHORIZED_SOURCE
    )
    assert status_of({**base, "disposition": "denied"}) is ApprovalStatus.DENIED_DISPOSITION
    assert status_of({**base, "expires_at": "2026-12-08T01:00:00Z"}) is ApprovalStatus.EXPIRED
    assert status_of({**base, "issued_at": "2026-12-08T13:00:00Z"}) is (
        ApprovalStatus.NOT_YET_VALID
    )
    assert status_of(base, revoked=frozenset({"appr-1"})) is ApprovalStatus.REVOKED
    exceeding = artifact_for(
        decision,
        escalation,
        approval_scope={
            "task_scope_id": "scope-1",
            "paths": [{"path": "docs/secret.txt", "permissions": ["modify"]}],
        },
    )
    assert status_of(exceeding) is ApprovalStatus.SCOPE_EXCEEDS_TASK_SCOPE
    assert status_of({"bogus": True}) is ApprovalStatus.MALFORMED
    assert status_of(None) is ApprovalStatus.MISSING
    result = dispatch(
        boundary,
        request,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data={**base, "disposition": "denied"},
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.decision.outcome is DecisionOutcome.PENDING
    assert result.execution is None
    assert (repo / "docs/a.txt").read_text(encoding="utf-8") == "old"


def test_replay_token_change_is_a_different_authorization_question(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs/a.txt").write_text("old", encoding="utf-8")
    first = write_request(replay_token="tok-1")
    _, scope, boundary, decision, escalation = pending_setup(repo, first)
    artifact = artifact_for(decision, escalation)
    second = write_request(replay_token="tok-2")
    second_pending = dispatch(boundary, second, task_scope=scope, budget_state="attempts 0/3")
    assert second_pending.decision.outcome is DecisionOutcome.PENDING
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    second_escalation = build_escalation(second, second_pending.decision, bundle, deadline=DEADLINE)
    validation = validate_approval(
        artifact,
        request=second,
        bundle=bundle,
        decision=second_pending.decision,
        escalation=second_escalation,
        task_scope=scope,
        evaluation_time=NOW,
    )
    assert validation.status is ApprovalStatus.FINGERPRINT_MISMATCH


def test_t3_stays_denied_and_time_alone_never_approves(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    dangerous = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-9",
        tool="system.shutdown",
        params={},
    )
    assert evaluate(dangerous, bundle, budget_state="attempts 0/3", approved=True).outcome is (
        DecisionOutcome.DENY
    )
    boundary = ExecutionBoundary(
        bundle, repo, FileSystemEvidenceStore(tmp_path / "boundary-evidence")
    )
    result = dispatch(boundary, dangerous, task_scope=scope, budget_state="attempts 0/3")
    assert result.decision.outcome is DecisionOutcome.DENY
    request = write_request()
    later = datetime(2030, 1, 1, tzinfo=UTC)
    still_pending = dispatch(
        boundary, request, task_scope=scope, budget_state="attempts 0/3", evaluation_time=later
    )
    assert still_pending.decision.outcome is DecisionOutcome.PENDING


def test_changed_bundle_reevaluates_against_current_policy(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs/a.txt").write_text("old", encoding="utf-8")
    request = write_request()
    _, scope, first_boundary, decision, escalation = pending_setup(repo, request)
    first_store = first_boundary._store
    assert isinstance(first_store, FileSystemEvidenceStore)
    first_store.close()
    artifact = artifact_for(decision, escalation)
    hardened = dict(BUNDLE_DICT)
    hardened["rules"] = [
        {"tool": "repo.write_file", "capability_class": "L3", "authority_tier": "T3"},
        {"tool": "repo.read_file", "capability_class": "L0", "authority_tier": "T0"},
        {"tool": "system.shutdown", "capability_class": "L3", "authority_tier": "T3"},
    ]
    boundary = ExecutionBoundary(
        PolicyBundle.from_dict(hardened),
        repo,
        FileSystemEvidenceStore(tmp_path / "boundary-evidence"),
    )
    result = dispatch(
        boundary,
        request,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.decision.outcome is DecisionOutcome.DENY
    assert result.execution is None
    assert (repo / "docs/a.txt").read_text(encoding="utf-8") == "old"

    hardened["rules"] = [
        {"tool": "repo.write_file", "capability_class": "L3", "authority_tier": "T2"}
    ]
    second_store = boundary._store
    assert isinstance(second_store, FileSystemEvidenceStore)
    second_store.close()
    boundary = ExecutionBoundary(
        PolicyBundle.from_dict(hardened),
        repo,
        FileSystemEvidenceStore(tmp_path / "boundary-evidence"),
    )
    stale = dispatch(
        boundary,
        request,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert stale.decision.outcome is DecisionOutcome.PENDING
    assert stale.approval_validation is not None
    assert stale.approval_validation.status is ApprovalStatus.ESCALATION_MISMATCH
    assert stale.execution is None
    assert (repo / "docs/a.txt").read_text(encoding="utf-8") == "old"


def test_approval_evidence_is_immutable_and_prior_records_untouched(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs/a.txt").write_text("old", encoding="utf-8")
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    request = write_request()
    _, scope, boundary, decision, escalation = pending_setup(repo, request)
    decision_record = build_record(request, decision)
    assert store.put(decision_record).status is StoreStatus.STORED
    artifact = artifact_for(decision, escalation, issued_at="2026-12-08T00:00:00.123456Z")
    result = dispatch(
        boundary,
        request,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.approval_validation is not None
    with pytest.raises(ValueError, match="parent"):
        build_execution_record(decision_record, result.decision, result.execution)
    persisted = record_approval(
        store,
        ApprovalArtifact.from_dict(artifact),
        result.approval_validation,
        decision=decision,
        evaluation_time=NOW,
        reevaluation_outcome=result.decision.outcome.value,
    )
    assert persisted.put.status is StoreStatus.STORED
    assert result.approval_put == persisted.put
    boundary_store = boundary._store
    assert isinstance(boundary_store, FileSystemEvidenceStore)
    boundary_store.close()
    verify_store = FileSystemEvidenceStore(tmp_path / "boundary-evidence")
    assert (
        verify_store.get(result.approval_put.record_id).data == persisted.record.canonical_bytes()
    )
    verify_store.close()
    record = persisted.record
    assert record.schema_version == "2"
    assert record.issued_at == "2026-12-08T00:00:00.123456Z"
    assert record.expires_at == "2026-12-09T00:00:00.000000Z"
    assert record.evaluation_time == "2026-12-08T12:00:00.000000Z"
    for issued in ("2026-12-08T00:00:00.123456+00:00", "2026-12-08T01:00:00.123456+01:00"):
        equivalent = ApprovalArtifact.from_dict(
            {**artifact, "issued_at": issued, "expires_at": "2026-12-09T01:00:00+01:00"}
        )
        same = build_approval_record(
            equivalent,
            result.approval_validation,
            decision=decision,
            evaluation_time=NOW.astimezone(timezone(timedelta(hours=-5))),
            reevaluation_outcome=result.decision.outcome.value,
        )
        assert same.canonical_bytes() == record.canonical_bytes()
        assert same.record_id == record.record_id
    assert record.approval_id == "appr-1"
    assert record.request_fingerprint == decision.request_fingerprint
    assert record.escalation_id == escalation.escalation_id
    assert record.validation_status == "valid"
    assert record.reevaluation_outcome == "allow"
    assert store.get(record.record_id).data == record.canonical_bytes()
    assert store.get(decision_record.record_id).data == decision_record.canonical_bytes()


@pytest.fixture
def validation_context(tmp_path: Path) -> dict[str, object]:
    request = write_request()
    bundle, scope, _, decision, escalation = pending_setup(tmp_path / "repo", request)
    return dict(
        request=request, bundle=bundle, task_scope=scope, decision=decision, escalation=escalation
    )


def unchecked_artifact(state: dict[str, object]) -> ApprovalArtifact:
    artifact = object.__new__(ApprovalArtifact)
    vars(artifact).update(state)
    return artifact


@pytest.mark.parametrize(
    "field",
    [
        "approval_id",
        "request_fingerprint",
        "escalation_id",
        "approver_identity",
        "authorization_source",
        "disposition",
        "approval_scope",
        "issued_at",
        "expires_at",
    ],
)
def test_structural_parity_for_required_fields(field: str, validation_context: dict) -> None:
    wire = artifact_for(validation_context["decision"], validation_context["escalation"])
    state = vars(ApprovalArtifact.from_dict(wire))
    missing = {key: value for key, value in wire.items() if key != field}
    with pytest.raises(ValueError):
        ApprovalArtifact.from_dict(missing)
    missing_state = {key: value for key, value in state.items() if key != field}
    for data in (missing, unchecked_artifact(missing_state)):
        assert (
            validate_approval(data, evaluation_time=NOW, **validation_context).status
            is ApprovalStatus.MALFORMED
        )
    for value in (None, "", 7):
        if value is None and field == "expires_at":
            continue
        bad_wire = {**wire, field: value}
        bad_state = {**state, field: value}
        with pytest.raises(ValueError):
            ApprovalArtifact.from_dict(bad_wire)
        with pytest.raises(ValueError):
            ApprovalArtifact(**bad_state)
        for data in (bad_wire, unchecked_artifact(bad_state)):
            assert (
                validate_approval(data, evaluation_time=NOW, **validation_context).status
                is ApprovalStatus.MALFORMED
            )


@pytest.mark.parametrize(
    "bad_scope",
    [
        ApprovalScope("", ()),
        ApprovalScope("scope-1", ["docs/a.txt"]),
        ApprovalScope("scope-1", (ScopedPath("docs/a.txt", frozenset()),)),
        ApprovalScope("scope-1", (ScopedPath("docs/a.txt", frozenset({"modify"})),)),
        ApprovalScope("scope-1", (ScopedPath("../a", frozenset({Permission.READ})),)),
        ApprovalScope("scope-1", (ScopedPath("a", frozenset({Permission.READ})),) * 2),
    ],
)
def test_malformed_nested_scope_returns_status(
    bad_scope: ApprovalScope, validation_context: dict
) -> None:
    wire = artifact_for(validation_context["decision"], validation_context["escalation"])
    state = {**vars(ApprovalArtifact.from_dict(wire)), "approval_scope": bad_scope}
    with pytest.raises(ValueError):
        ApprovalArtifact(**state)
    assert (
        validate_approval(
            unchecked_artifact(state), evaluation_time=NOW, **validation_context
        ).status
        is ApprovalStatus.MALFORMED
    )


def test_timestamp_types_boundaries_and_legacy_state(validation_context: dict) -> None:
    wire = artifact_for(validation_context["decision"], validation_context["escalation"])
    current = ApprovalArtifact.from_dict(wire)
    legacy_state = {
        **vars(current),
        "issued_at": wire["issued_at"],
        "expires_at": wire["expires_at"],
    }
    legacy = unchecked_artifact(legacy_state)
    assert validate_approval(legacy, evaluation_time=NOW, **validation_context).is_fact
    assert pickle.loads(pickle.dumps(legacy)) == current
    assert pickle.loads(pickle.dumps(current)) == current
    for name in ("issued_at", "expires_at"):
        for change in (replace, copy.replace):
            with pytest.raises(ValueError):
                change(current, **{name: wire[name]})
        for bad in (
            "invalid",
            NOW.replace(tzinfo=None),
            datetime.min.replace(tzinfo=timezone(timedelta(hours=1))),
        ):
            with pytest.raises(ValueError):
                replace(current, **{name: bad})
            malformed = unchecked_artifact({**legacy_state, name: bad})
            assert (
                validate_approval(malformed, evaluation_time=NOW, **validation_context).status
                is ApprovalStatus.MALFORMED
            )
            with pytest.raises(ValueError):
                pickle.loads(pickle.dumps(malformed))
        with pytest.raises(ValueError):
            ApprovalArtifact.from_dict({**wire, name: NOW})
        for value in ("2026-12-08T12:00:00", "0001-01-01T00:00:00+01:00"):
            assert (
                validate_approval(
                    {**wire, name: value}, evaluation_time=NOW, **validation_context
                ).status
                is ApprovalStatus.MALFORMED
            )
    for bad_time in (
        None,
        NOW.isoformat(),
        7,
        NOW.replace(tzinfo=None),
        datetime.max.replace(tzinfo=timezone(-timedelta(hours=1))),
    ):
        assert (
            validate_approval(current, evaluation_time=bad_time, **validation_context).status
            is ApprovalStatus.MALFORMED
        )
    assert (
        validate_approval(None, evaluation_time=None, **validation_context).status
        is ApprovalStatus.MISSING
    )
    at_limit = replace(current, issued_at=NOW, expires_at=NOW)
    assert validate_approval(at_limit, evaluation_time=NOW, **validation_context).is_fact
    inverted = replace(current, issued_at=NOW, expires_at=NOW - timedelta(seconds=1))
    assert (
        validate_approval(
            inverted, evaluation_time=inverted.expires_at, **validation_context
        ).status
        is ApprovalStatus.NOT_YET_VALID
    )
    assert (
        validate_approval(inverted, evaluation_time=NOW, **validation_context).status
        is ApprovalStatus.EXPIRED
    )
    assert validate_approval(
        {**wire, "expires_at": None},
        evaluation_time=datetime.max.replace(tzinfo=UTC),
        **validation_context,
    ).is_fact


def test_pending_boundary_rejects_malformed_approval_before_io(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    target = repo / "docs/a.txt"
    target.write_bytes(b"original")
    request = write_request()
    _, scope, boundary, decision, escalation = pending_setup(repo, request)
    wire = artifact_for(decision, escalation)
    state = vars(ApprovalArtifact.from_dict(wire))
    for field, value in (("approver_identity", ""), ("issued_at", "invalid")):
        for data in ({**wire, field: value}, unchecked_artifact({**state, field: value})):
            result = dispatch(
                boundary,
                request,
                task_scope=scope,
                budget_state="attempts 0/3",
                approval_data=data,
                escalation=escalation,
                evaluation_time=NOW,
            )
            assert result.decision == decision
            assert result.approval_validation is not None
            assert result.approval_validation.status is ApprovalStatus.MALFORMED
            assert result.decision_put is not None
            assert result.decision_put.status in (
                StoreStatus.STORED,
                StoreStatus.ALREADY_PRESENT,
            )
            assert result.execution is result.execution_put is result.approval_put is None
            assert target.read_bytes() == b"original"
            assert len(list((tmp_path / "boundary-evidence").rglob("*.json"))) == 1


@pytest.mark.parametrize("error", [ValueError, TypeError, RuntimeError])
def test_boundary_handles_only_expected_validation_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    request = write_request()
    _, scope, boundary, decision, escalation = pending_setup(tmp_path / "repo", request)

    def fail(*args: object, **kwargs: object) -> None:
        raise error("validator failure")

    operation_id = boundary.prepare(request, task_scope=scope, budget_state="attempts 0/3")
    monkeypatch.setattr("aegis.boundary.validate_approval", fail)
    kwargs = dict(
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact_for(decision, escalation),
        escalation=escalation,
        evaluation_time=NOW,
    )
    if error is RuntimeError:
        with pytest.raises(RuntimeError, match="validator failure"):
            boundary.execute(request, operation_id=operation_id, **kwargs)
    else:
        result = boundary.execute(request, operation_id=operation_id, **kwargs)
        assert result.decision == decision
        assert (
            result.approval_validation is not None
            and result.approval_validation.status is ApprovalStatus.MALFORMED
        )
        assert result.decision_put is not None
        assert result.decision_put.status in (
            StoreStatus.STORED,
            StoreStatus.ALREADY_PRESENT,
        )
        assert result.execution is result.approval_put is result.execution_put is None
    assert len(list((tmp_path / "boundary-evidence").rglob("*.json"))) == 1
