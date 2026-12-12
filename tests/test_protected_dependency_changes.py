import json
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_boundary import ControlledProvider, dispatch

from aegis import ExecutionBoundary, PolicyBundle, TaskScope, ToolCallRequest
from aegis.approval import ApprovalStatus
from aegis.boundary import BoundaryResult
from aegis.boundary_detector import ProtectedAction, ProtectedVerdict, detect, digest_bytes
from aegis.engine import evaluate
from aegis.escalation import AssembledEscalation, build_escalation
from aegis.evidence import build_record
from aegis.mediator import ExecutionStatus, RepositoryMediator
from aegis.operation_provider import Completion, OperationIntent, OperationProof
from aegis.policy import DecisionOutcome, PolicyDecision, RecoveryFacts
from aegis.storage import FileSystemEvidenceStore, StoreStatus

RULE_ID = "protected-dependency-change"
ACTION = ProtectedAction(path="pyproject.toml", field="[project].dependencies", rule_id=RULE_ID)

BUNDLE_DICT: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [
        {"tool": "repo.write_file", "capability_class": "L1", "authority_tier": "T1"},
        {"tool": "repo.create_file", "capability_class": "L1", "authority_tier": "T1"},
    ],
    "protected_actions": [
        {"path": "pyproject.toml", "field": "[project].dependencies", "rule_id": RULE_ID}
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
    "paths": [{"path": "pyproject.toml", "permissions": ["read", "modify"]}],
}

CHECKED = '[project]\nname = "aegis"\ndescription = "old"\ndependencies = ["requests>=2.0"]\n'
PROPOSED = CHECKED.replace("requests>=2.0", "requests>=3.0")
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
DEADLINE = "2026-12-09T00:00:00Z"


def make_boundary(tmp_path: Path) -> tuple[ExecutionBoundary, Path, FileSystemEvidenceStore]:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(CHECKED, encoding="utf-8")
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), repo, store)
    return boundary, repo, store


def make_request(content: str, *, action_id: str = "action-1") -> ToolCallRequest:
    return ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id=action_id,
        tool="repo.write_file",
        params={"path": "pyproject.toml", "content": content},
    )


def protected_block(result: BoundaryResult, store: FileSystemEvidenceStore) -> dict[str, object]:
    put = result.assessment_put
    assert put is not None
    block = json.loads(store.get(put.record_id).data)
    assert isinstance(block, dict)
    return block


def artifact_for(
    request: ToolCallRequest,
    pending_decision: PolicyDecision,
    bundle: PolicyBundle,
    *,
    protected_binding: bool,
) -> tuple[dict[str, object], AssembledEscalation]:
    escalation = build_escalation(request, pending_decision, bundle, deadline=DEADLINE)
    artifact: dict[str, object] = {
        "approval_id": "appr-1",
        "request_fingerprint": pending_decision.request_fingerprint,
        "escalation_id": escalation.escalation_id,
        "approver_identity": "ian",
        "authorization_source": "ian",
        "disposition": "approved",
        "approval_scope": {
            "task_scope_id": "scope-1",
            "paths": [{"path": "pyproject.toml", "permissions": ["modify"]}],
        },
        "issued_at": "2026-12-08T00:00:00Z",
        "expires_at": "2026-12-09T00:00:00Z",
    }
    if protected_binding:
        artifact["protected_rule_id"] = RULE_ID
        artifact["protected_path"] = "pyproject.toml"
        artifact["protected_checked_digest"] = digest_bytes(CHECKED.encode("utf-8"))
        artifact["protected_proposed_digest"] = digest_bytes(PROPOSED.encode("utf-8"))
    return artifact, escalation


def test_ordinary_description_edit_succeeds_and_records_ordinary(tmp_path: Path) -> None:
    boundary, repo, store = make_boundary(tmp_path)
    scope = TaskScope.from_dict(SCOPE_DICT)
    content = CHECKED.replace('description = "old"', 'description = "new"')
    request = make_request(content)
    result = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    assert result.decision.outcome is DecisionOutcome.ALLOW
    assert result.execution is not None
    assert result.execution.status is ExecutionStatus.EXECUTED
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == content
    block = protected_block(result, store)
    assert block["verdict"] == "ordinary"
    assert block["rule_id"] == RULE_ID
    assert block["approval_id"] is None


def test_dependency_change_stops_without_approval(tmp_path: Path) -> None:
    boundary, repo, store = make_boundary(tmp_path)
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    result = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    assert result.decision.outcome is DecisionOutcome.PENDING
    assert result.execution is None
    assert not result.mediator_invoked
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == CHECKED
    assert result.decision_put is not None
    assert result.decision_put.status in (StoreStatus.STORED, StoreStatus.ALREADY_PRESENT)
    block = protected_block(result, store)
    assert block["verdict"] == "protected"
    assert block["rule_id"] == RULE_ID
    assert block["checked_digest"] == digest_bytes(CHECKED.encode("utf-8"))
    assert block["proposed_digest"] == digest_bytes(PROPOSED.encode("utf-8"))


def test_exact_approved_change_succeeds_with_attributable_evidence(tmp_path: Path) -> None:
    boundary, repo, store = make_boundary(tmp_path)
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    pending = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    assert pending.decision.outcome is DecisionOutcome.PENDING
    artifact, escalation = artifact_for(request, pending.decision, bundle, protected_binding=True)
    approved = dispatch(
        boundary,
        request,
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
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == PROPOSED
    block = protected_block(approved, store)
    assert block["verdict"] == "protected"
    assert block["rule_id"] == RULE_ID
    assert block["path"] == "pyproject.toml"
    assert block["checked_digest"] == digest_bytes(CHECKED.encode("utf-8"))
    assert block["proposed_digest"] == digest_bytes(PROPOSED.encode("utf-8"))
    assert block["approval_id"] == "appr-1"
    assert approved.approval_put is not None
    approval_content = json.loads(store.get(approved.approval_put.record_id).data)
    assert approval_content["approver_identity"] == "ian"
    assert approval_content["protected_rule_id"] == RULE_ID
    assert approval_content["protected_checked_digest"] == digest_bytes(CHECKED.encode("utf-8"))
    assert approval_content["protected_proposed_digest"] == digest_bytes(PROPOSED.encode("utf-8"))


def test_generic_approval_does_not_authorize_a_protected_change(tmp_path: Path) -> None:
    boundary, repo, _store = make_boundary(tmp_path)
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    pending = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    artifact, escalation = artifact_for(request, pending.decision, bundle, protected_binding=False)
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
    assert result.approval_validation.status is ApprovalStatus.PROTECTED_MISMATCH
    assert result.decision.outcome is DecisionOutcome.PENDING
    assert result.execution is None
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == CHECKED


def test_target_changed_after_approval_prevents_the_write(tmp_path: Path) -> None:
    boundary, repo, _store = make_boundary(tmp_path)
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    pending = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    artifact, escalation = artifact_for(request, pending.decision, bundle, protected_binding=True)
    changed = CHECKED.replace('description = "old"', 'description = "changed"')
    (repo / "pyproject.toml").write_text(changed, encoding="utf-8")
    result = dispatch(
        boundary,
        request,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.decision.outcome is DecisionOutcome.PENDING
    assert result.execution is None
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == changed


def make_guarded_decision(
    repo: Path, request: ToolCallRequest, scope: TaskScope, *, proposed: str = PROPOSED
) -> PolicyDecision:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    inspected = RepositoryMediator(repo).inspect("pyproject.toml")
    assert inspected is not None
    assessment = detect(inspected.data, proposed.encode("utf-8"), ACTION)
    assessment = replace(assessment, checked_identity=inspected.identity)
    return evaluate(
        request,
        bundle,
        budget_state="attempts 0/3",
        approved=True,
        task_scope=scope,
        protected=assessment,
        protected_approved=True,
    )


def mediator_dispatch(
    mediator: RepositoryMediator,
    request: ToolCallRequest,
    decision: PolicyDecision,
    scope: TaskScope,
) -> ExecutionStatus:
    parent = build_record(request, decision)
    operation_id = OperationIntent.issue(
        mediator.repository, decision.request_fingerprint, parent.record_id, scope
    )
    result = mediator.execute(request, decision, scope, operation_id=operation_id)
    return result.status


def test_mediator_guard_stops_when_target_changed_after_decision(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    target = repo / "pyproject.toml"
    target.write_text(CHECKED, encoding="utf-8")
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    decision = make_guarded_decision(repo, request, scope)
    changed = CHECKED.replace('description = "old"', 'description = "changed"')
    target.write_text(changed, encoding="utf-8")
    status = mediator_dispatch(RepositoryMediator(repo), request, decision, scope)
    assert status is ExecutionStatus.TARGET_CONFLICT
    assert target.read_text(encoding="utf-8") == changed


def test_mediator_guard_stops_when_path_is_replaced_after_decision(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    target = repo / "pyproject.toml"
    target.write_text(CHECKED, encoding="utf-8")
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    decision = make_guarded_decision(repo, request, scope)
    replacement = tmp_path / "replacement.toml"
    replacement_text = CHECKED.replace('name = "aegis"', 'name = "other"')
    replacement.write_text(replacement_text, encoding="utf-8")
    replacement.replace(target)
    status = mediator_dispatch(RepositoryMediator(repo), request, decision, scope)
    assert status is ExecutionStatus.TARGET_CONFLICT
    assert target.read_text(encoding="utf-8") == replacement_text


def test_mediator_guard_executes_the_exact_approved_change(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    target = repo / "pyproject.toml"
    target.write_text(CHECKED, encoding="utf-8")
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    decision = make_guarded_decision(repo, request, scope)
    status = mediator_dispatch(RepositoryMediator(repo), request, decision, scope)
    assert status is ExecutionStatus.EXECUTED
    assert target.read_bytes() == PROPOSED.encode("utf-8")


def test_indeterminate_comparison_stops_the_write_with_reason(tmp_path: Path) -> None:
    boundary, repo, store = make_boundary(tmp_path)
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request("dependencies = [")
    result = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    assert result.decision.outcome is DecisionOutcome.DENY
    assert result.execution is None
    assert RULE_ID in result.decision.reason
    assert "indeterminate" in result.decision.reason
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == CHECKED
    block = protected_block(result, store)
    assert block["verdict"] == "indeterminate"
    assert block["rule_id"] == RULE_ID


def test_mediator_guard_stops_a_stale_ordinary_edit(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    target = repo / "pyproject.toml"
    target.write_text(CHECKED, encoding="utf-8")
    scope = TaskScope.from_dict(SCOPE_DICT)
    edited = CHECKED.replace('description = "old"', 'description = "new"')
    request = make_request(edited)
    decision = make_guarded_decision(repo, request, scope, proposed=edited)
    assert decision.protected is not None
    assert decision.protected.verdict is ProtectedVerdict.ORDINARY
    intervening = CHECKED.replace("requests>=2.0", "requests>=3.0")
    target.write_text(intervening, encoding="utf-8")
    status = mediator_dispatch(RepositoryMediator(repo), request, decision, scope)
    assert status is ExecutionStatus.TARGET_CONFLICT
    assert target.read_text(encoding="utf-8") == intervening


def test_mediator_guard_detects_same_content_replacement(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    target = repo / "pyproject.toml"
    target.write_text(CHECKED, encoding="utf-8")
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    decision = make_guarded_decision(repo, request, scope)
    twin = tmp_path / "twin.toml"
    twin.write_text(CHECKED, encoding="utf-8")
    twin.replace(target)
    assert target.read_bytes() == CHECKED.encode("utf-8")
    status = mediator_dispatch(RepositoryMediator(repo), request, decision, scope)
    assert status is ExecutionStatus.TARGET_CONFLICT
    assert target.read_bytes() == CHECKED.encode("utf-8")


def test_reconcile_after_successful_ordinary_edit(tmp_path: Path) -> None:
    boundary, repo, _store = make_boundary(tmp_path)
    scope = TaskScope.from_dict(SCOPE_DICT)
    content = CHECKED.replace('description = "old"', 'description = "new"')
    request = make_request(content)
    result = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    assert result.completion is Completion.COMMITTED
    assert result.operation_id is not None
    reconciled = boundary.reconcile(
        request,
        operation_id=result.operation_id,
        task_scope=scope,
        budget_state="attempts 0/3",
    )
    assert reconciled.completion is Completion.UNKNOWN
    assert reconciled.execution is not None
    assert reconciled.execution.status is ExecutionStatus.UNKNOWN
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == content


@pytest.mark.parametrize(("capability", "tier"), [("L1", "T1"), ("L2", "T2")])
def test_reconcile_after_protected_change_returns_proven_commit(
    tmp_path: Path, capability: str, tier: str
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(CHECKED, encoding="utf-8")
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    provider = ControlledProvider()
    bundle = PolicyBundle.from_dict(
        dict(
            BUNDLE_DICT,
            rules=[
                {"tool": "repo.write_file", "capability_class": capability, "authority_tier": tier}
            ],
        )
    )
    boundary = ExecutionBoundary(bundle, repo, store, provider=provider)
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    pending = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    artifact, escalation = artifact_for(request, pending.decision, bundle, protected_binding=True)
    approved = dispatch(
        boundary,
        request,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert approved.completion is Completion.COMMITTED
    assert approved.operation_id is not None
    assert approved.execution is not None
    provider.proof = OperationProof(
        approved.operation_id,
        Completion.COMMITTED,
        approved.execution.content_hash,
        approved.execution.size,
    )
    narrowed = TaskScope.from_dict(
        {
            "scope_id": "scope-1",
            "task_id": "task-1",
            "authorization_source": "ian",
            "paths": [{"path": "pyproject.toml", "permissions": ["modify"]}],
        }
    )
    reconciled = boundary.reconcile(
        request,
        operation_id=approved.operation_id,
        task_scope=narrowed,
        budget_state="attempts 0/3",
    )
    assert reconciled.completion is Completion.COMMITTED
    assert reconciled.execution is not None
    assert reconciled.execution.status is ExecutionStatus.EXECUTED
    assert reconciled.execution.content_hash == approved.execution.content_hash
    assert reconciled.execution.size == approved.execution.size
    assert provider.queries == [approved.operation_id]
    assert not reconciled.mediator_invoked
    assert reconciled.execution.decision.outcome is DecisionOutcome.ALLOW
    if tier == "T2":
        assert reconciled.decision.outcome is DecisionOutcome.PENDING
        assert reconciled.decision_put is not None
        assert reconciled.decision_put.status in (StoreStatus.STORED, StoreStatus.ALREADY_PRESENT)
    retry_inputs = dict(
        operation_id=approved.operation_id,
        task_scope=narrowed,
        budget_state="attempts 0/3",
        recovery_facts=RecoveryFacts(state_integrity_ok=True),
    )
    recovered = boundary.retry(request, **retry_inputs)
    assert recovered.completion is Completion.COMMITTED
    assert not recovered.mediator_invoked
    provider.proof = OperationProof(
        approved.operation_id,
        Completion.NO_EXECUTION,
        executor_stopped=True,
        precondition_holds=True,
    )
    withheld = boundary.retry(request, **retry_inputs)
    assert withheld.completion is Completion.NO_EXECUTION
    assert not withheld.mediator_invoked
    assert provider.claims == [(approved.operation_id, False)]
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == PROPOSED


def test_reconcile_rejects_a_different_operations_handle(tmp_path: Path) -> None:
    boundary, _repo, _store = make_boundary(tmp_path)
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    first = make_request(PROPOSED)
    other_content = CHECKED.replace("requests>=2.0", "requests>=3.1")
    other = make_request(other_content, action_id="action-2")
    first_pending = dispatch(boundary, first, task_scope=scope, budget_state="attempts 0/3")
    artifact, escalation = artifact_for(
        first, first_pending.decision, bundle, protected_binding=True
    )
    approved = dispatch(
        boundary,
        first,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert approved.operation_id is not None
    other_pending = dispatch(boundary, other, task_scope=scope, budget_state="attempts 0/3")
    other_artifact, other_escalation = artifact_for(
        other, other_pending.decision, bundle, protected_binding=True
    )
    other_approved = dispatch(
        boundary,
        other,
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=other_artifact,
        escalation=other_escalation,
        evaluation_time=NOW,
    )
    assert other_approved.operation_id is not None
    assert other_approved.operation_id != approved.operation_id
    narrowed = TaskScope.from_dict(
        {
            "scope_id": "scope-1",
            "task_id": "task-1",
            "authorization_source": "ian",
            "paths": [{"path": "pyproject.toml", "permissions": ["modify"]}],
        }
    )
    with pytest.raises(ValueError, match="operation ID"):
        boundary.reconcile(
            first,
            operation_id=other_approved.operation_id,
            task_scope=narrowed,
            budget_state="attempts 0/3",
        )


def test_same_content_replacement_after_approval_stops_dispatch(tmp_path: Path) -> None:
    boundary, repo, _store = make_boundary(tmp_path)
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(PROPOSED)
    pending = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    artifact, escalation = artifact_for(request, pending.decision, bundle, protected_binding=True)
    target = repo / "pyproject.toml"
    twin = tmp_path / "twin.toml"
    twin.write_text(CHECKED, encoding="utf-8")
    twin.replace(target)
    assert target.read_bytes() == CHECKED.encode("utf-8")
    result = boundary.execute(
        request,
        operation_id=boundary.prepare(
            request,
            task_scope=scope,
            budget_state="attempts 0/3",
            approval_data=artifact,
            escalation=escalation,
            evaluation_time=NOW,
        ),
        task_scope=scope,
        budget_state="attempts 0/3",
        approval_data=artifact,
        escalation=escalation,
        evaluation_time=NOW,
    )
    assert result.decision.outcome is DecisionOutcome.PENDING
    assert result.approval_validation is not None
    assert result.approval_validation.status is ApprovalStatus.ESCALATION_MISMATCH
    assert result.execution is None
    assert target.read_bytes() == CHECKED.encode("utf-8")


def test_create_only_grant_on_configured_path_triggers_zero_inspection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0
    original = RepositoryMediator.inspect

    def counting(self: RepositoryMediator, normalized: str) -> object:
        nonlocal calls
        calls += 1
        return original(self, normalized)

    monkeypatch.setattr(RepositoryMediator, "inspect", counting)
    boundary, repo, _store = make_boundary(tmp_path)
    scope = TaskScope.from_dict(
        {
            "scope_id": "scope-3",
            "task_id": "task-1",
            "authorization_source": "ian",
            "paths": [{"path": "pyproject.toml", "permissions": ["create"]}],
        }
    )
    result = dispatch(
        boundary, make_request(PROPOSED), task_scope=scope, budget_state="attempts 0/3"
    )
    assert result.decision.protected is None
    assert calls == 0
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == CHECKED


@pytest.mark.parametrize(
    ("action", "message"),
    [
        (replace(ACTION, field="[project].version"), "unsupported protected field"),
        (replace(ACTION, path="./pyproject.toml"), "path"),
        (replace(ACTION, rule_id=""), "rule_id"),
    ],
)
def test_bundle_rejects_invalid_protected_rule(action: ProtectedAction, message: str) -> None:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    with pytest.raises(ValueError, match=message):
        PolicyBundle.from_dict(dict(BUNDLE_DICT, protected_actions=[asdict(action)]))
    with pytest.raises(ValueError, match=message):
        PolicyBundle(bundle.provenance, bundle.rules, bundle.recovery_budget, (action,))


def test_bundle_rejects_multiple_rules_for_one_path() -> None:
    with pytest.raises(ValueError, match="protected_actions"):
        PolicyBundle.from_dict(dict(BUNDLE_DICT, protected_actions=None))
    bundle_dict = dict(BUNDLE_DICT)
    bundle_dict["protected_actions"] = [
        {"path": "pyproject.toml", "field": "[project].dependencies", "rule_id": "rule-a"},
        {"path": "pyproject.toml", "field": "[project].dependencies", "rule_id": "rule-b"},
    ]
    with pytest.raises(ValueError, match="duplicate protected action"):
        PolicyBundle.from_dict(bundle_dict)


def test_escalation_binds_the_checked_baseline(tmp_path: Path) -> None:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    scope = TaskScope.from_dict(SCOPE_DICT)
    escalations = []
    for baseline in (CHECKED, CHECKED.replace('name = "aegis"', 'name = "other"')):
        repo = tmp_path / f"repo-{len(escalations)}"
        repo.mkdir()
        (repo / "pyproject.toml").write_text(baseline, encoding="utf-8")
        boundary = ExecutionBoundary(
            bundle, repo, FileSystemEvidenceStore(tmp_path / f"ev-{len(escalations)}")
        )
        request = make_request(PROPOSED)
        pending = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
        assert pending.decision.outcome is DecisionOutcome.PENDING
        escalations.append(build_escalation(request, pending.decision, bundle, deadline=DEADLINE))
    assert escalations[0].escalation_id != escalations[1].escalation_id
    evidence = escalations[0].escalation.evidence
    assert RULE_ID in evidence
    assert digest_bytes(CHECKED.encode("utf-8")) in evidence
    assert "requests>=3.0" in evidence
    assert "requests>=2.0" in evidence


def test_prohibited_tool_triggers_zero_inspection_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0
    original = RepositoryMediator.inspect

    def counting(self: RepositoryMediator, normalized: str) -> object:
        nonlocal calls
        calls += 1
        return original(self, normalized)

    monkeypatch.setattr(RepositoryMediator, "inspect", counting)
    bundle_dict = dict(BUNDLE_DICT)
    bundle_dict["rules"] = [
        {"tool": "repo.write_file", "capability_class": "L3", "authority_tier": "T3"}
    ]
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(CHECKED, encoding="utf-8")
    boundary = ExecutionBoundary(
        PolicyBundle.from_dict(bundle_dict), repo, FileSystemEvidenceStore(tmp_path / "evidence")
    )
    scope = TaskScope.from_dict(SCOPE_DICT)
    result = dispatch(
        boundary, make_request(PROPOSED), task_scope=scope, budget_state="attempts 0/3"
    )
    assert result.decision.outcome is DecisionOutcome.DENY
    assert result.decision.protected is None
    assert calls == 0


def test_missing_path_authority_triggers_zero_inspection_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0
    original = RepositoryMediator.inspect

    def counting(self: RepositoryMediator, normalized: str) -> object:
        nonlocal calls
        calls += 1
        return original(self, normalized)

    monkeypatch.setattr(RepositoryMediator, "inspect", counting)
    boundary, repo, _store = make_boundary(tmp_path)
    scope = TaskScope.from_dict(
        {
            "scope_id": "scope-2",
            "task_id": "task-1",
            "authorization_source": "ian",
            "paths": [{"path": "docs/a.txt", "permissions": ["read", "modify"]}],
        }
    )
    result = dispatch(
        boundary, make_request(PROPOSED), task_scope=scope, budget_state="attempts 0/3"
    )
    assert result.decision.protected is None
    assert calls == 0
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == CHECKED


def test_dynamic_dependencies_deny_before_mutation(tmp_path: Path) -> None:
    boundary, repo, store = make_boundary(tmp_path)
    dynamic = '[project]\nname = "aegis"\ndynamic = ["dependencies"]\n'
    (repo / "pyproject.toml").write_text(dynamic, encoding="utf-8")
    scope = TaskScope.from_dict(SCOPE_DICT)
    request = make_request(CHECKED)
    result = dispatch(boundary, request, task_scope=scope, budget_state="attempts 0/3")
    assert result.decision.outcome is DecisionOutcome.DENY
    assert "dynamic" in result.decision.reason
    assert result.execution is None
    assert (repo / "pyproject.toml").read_text(encoding="utf-8") == dynamic
    block = protected_block(result, store)
    assert block["verdict"] == "indeterminate"
    assert "dynamic" in str(block["detail"])
