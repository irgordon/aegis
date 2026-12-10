import hashlib
import json
from pathlib import Path

import pytest
from test_boundary import BUNDLE_DICT, make_scope

from aegis.api import Escalation, Status, ToolCallRequest, ToolCallResponse
from aegis.boundary import DeniedRequest, ExecutionBoundary, PreparedRequest
from aegis.engine import PolicyBundle
from aegis.mediator import ExecutionStatus
from aegis.policy import DecisionOutcome
from aegis.storage import FileSystemEvidenceStore, StoreStatus

EXAMPLE_REQUEST: dict[str, object] = {
    "run_id": "run-123",
    "agent_id": "agent-01",
    "task_id": "task-456",
    "action_id": "action-789",
    "tool": "email.send_external",
    "params": {"to": "user@example.com", "subject": "Review"},
}


def make_escalation() -> Escalation:
    return Escalation(
        trigger="L2 action requires approval",
        evidence="tool email.send_external targets an external address",
        decision="send or do not send",
        options="approve, deny",
        recommendation="deny",
        impact="external communication leaves the system",
        reversibility="not reversible once sent",
        default_action="suspend and preserve state",
        deadline="2026-12-09T02:00:00Z",
    )


def test_example_request_from_api_spec_parses() -> None:
    request = ToolCallRequest.from_dict(EXAMPLE_REQUEST)
    assert request.run_id == "run-123"
    assert request.tool == "email.send_external"
    assert request.params == {"to": "user@example.com", "subject": "Review"}
    assert request.execution_id is None


@pytest.mark.parametrize("field", ["run_id", "agent_id", "task_id", "action_id", "tool", "params"])
def test_missing_required_field_is_rejected(field: str) -> None:
    data = {k: v for k, v in EXAMPLE_REQUEST.items() if k != field}
    with pytest.raises(ValueError):
        ToolCallRequest.from_dict(data)


def test_wrong_type_required_field_is_rejected() -> None:
    data = dict(EXAMPLE_REQUEST, run_id=123)
    with pytest.raises(ValueError):
        ToolCallRequest.from_dict(data)


def test_params_must_be_an_object() -> None:
    data = dict(EXAMPLE_REQUEST, params="not-an-object")
    with pytest.raises(ValueError):
        ToolCallRequest.from_dict(data)


def test_attempt_number_must_be_a_real_int() -> None:
    data = dict(EXAMPLE_REQUEST, attempt_number=True)
    with pytest.raises(ValueError):
        ToolCallRequest.from_dict(data)


@pytest.mark.parametrize(
    ("raw", "field_path"),
    [
        ({k: v for k, v in EXAMPLE_REQUEST.items() if k != "tool"}, "request.tool"),
        (dict(EXAMPLE_REQUEST, params="private argument"), "request.params"),
    ],
)
def test_prepare_raw_denies_with_parse_evidence(raw: dict, field_path: str, tmp_path: Path) -> None:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    repo = tmp_path / "repo"
    evidence_root = tmp_path / "evidence"
    store = FileSystemEvidenceStore(evidence_root)
    result = ExecutionBoundary(bundle, repo, store).prepare_raw(raw, budget_state="s")
    assert isinstance(result, DeniedRequest)
    assert result.denial.status is Status.DENIED
    assert result.denial.reason and field_path in result.denial.reason
    assert result.evidence_put.status is StoreStatus.STORED
    stored = store.get(result.evidence_put.record_id)
    assert stored.status is StoreStatus.STORED and stored.data is not None
    assert b"private argument" not in stored.data and b"user@example.com" not in stored.data
    assert result.evidence_put.record_id == "sha256:" + hashlib.sha256(stored.data).hexdigest()
    assert json.loads(stored.data) == {
        "record_kind": "malformed_request",
        "schema_version": "1",
        "stage": "parse",
        "status": "denied",
        "field_path": field_path,
        "reason": result.denial.reason,
    }
    assert len(list(evidence_root.rglob("*.json"))) == 1
    assert not repo.exists()

    unavailable = ExecutionBoundary(bundle, repo, None).prepare_raw(raw, budget_state="s")
    assert isinstance(unavailable, DeniedRequest)
    assert unavailable.denial == result.denial
    assert unavailable.evidence_put.status is StoreStatus.STORAGE_FAILURE


def test_prepare_raw_valid_request_dispatches_normally(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), repo, store)
    scope = make_scope()
    raw = dict(
        EXAMPLE_REQUEST,
        task_id=scope.task_id,
        tool="repo.create_file",
        params={"path": "docs/new.txt", "content": "hello"},
        extra="ignored",
    )
    prepared = boundary.prepare_raw(raw, task_scope=scope, budget_state="s")
    assert isinstance(prepared, PreparedRequest)
    assert prepared.request == ToolCallRequest.from_dict(raw)
    assert not (repo / "docs/new.txt").exists()
    result = boundary.execute(
        prepared.request, operation_id=prepared.operation_id, task_scope=scope, budget_state="s"
    )
    assert result.decision.outcome is DecisionOutcome.ALLOW and result.mediator_invoked
    assert result.execution is not None and result.execution.status is ExecutionStatus.EXECUTED
    assert (repo / "docs/new.txt").read_bytes() == b"hello"


def test_prepare_raw_propagates_internal_value_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    boundary = ExecutionBoundary(PolicyBundle.from_dict(BUNDLE_DICT), tmp_path / "repo", store)
    error = ValueError("internal parser error")

    def fail(data: object) -> ToolCallRequest:
        raise error

    monkeypatch.setattr(ToolCallRequest, "from_dict", staticmethod(fail))
    with pytest.raises(ValueError) as caught:
        boundary.prepare_raw(EXAMPLE_REQUEST, budget_state="s")
    assert caught.value is error
    assert not (tmp_path / "evidence").exists()


def test_status_exit_codes_match_api_spec() -> None:
    expected = {"ok": 0, "denied": 1, "pending": 2, "failed": 3, "blocked": 4}
    assert {s.value: s.exit_code for s in Status} == expected


def test_status_from_value_rejects_unknown() -> None:
    with pytest.raises(ValueError):
        Status.from_value("suspended")


def test_denied_response_requires_reason() -> None:
    with pytest.raises(ValueError):
        ToolCallResponse(status=Status.DENIED)
    response = ToolCallResponse(status=Status.DENIED, reason="tool not in policy")
    assert response.exit_code == 1


def test_pending_response_requires_approval_reason_and_escalation() -> None:
    with pytest.raises(ValueError):
        ToolCallResponse(status=Status.PENDING, reason="needs approval")
    response = ToolCallResponse(
        status=Status.PENDING,
        reason="needs approval",
        approval_id="appr-1",
        escalation=make_escalation(),
    )
    assert response.exit_code == 2


def test_blocked_response_requires_full_context() -> None:
    with pytest.raises(ValueError):
        ToolCallResponse(status=Status.BLOCKED, reason="budget exhausted")
    response = ToolCallResponse(
        status=Status.BLOCKED,
        reason="budget exhausted",
        authority_tier="T0",
        recovery_budget_state="attempts 3/3",
        evidence_ref="audit-42",
    )
    assert response.exit_code == 4


def test_ok_response_needs_no_extra_fields() -> None:
    response = ToolCallResponse(status=Status.OK, result="sent")
    assert response.exit_code == 0
