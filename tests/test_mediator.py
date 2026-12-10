import hashlib
import os
from pathlib import Path

import pytest

from aegis.api import ToolCallRequest
from aegis.engine import PolicyBundle, evaluate
from aegis.evidence import build_record
from aegis.mediator import ExecutionResult, ExecutionStatus, RepositoryMediator
from aegis.operation_provider import OperationIntent
from aegis.policy import PolicyDecision
from aegis.scope import TaskScope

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
        {"tool": "metrics.read", "capability_class": "L0", "authority_tier": "T0"},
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
        {"path": "src/b.py", "permissions": ["read", "modify"]},
    ],
}


def make_scope(data: dict[str, object] | None = None) -> TaskScope:
    return TaskScope.from_dict(data if data is not None else SCOPE_DICT)


def make_request(tool: str, params: dict[str, object]) -> ToolCallRequest:
    return ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool=tool,
        params=params,
    )


def decide(
    request: ToolCallRequest, scope: TaskScope | None, bundle_dict: dict[str, object] | None = None
) -> PolicyDecision:
    bundle = PolicyBundle.from_dict(bundle_dict if bundle_dict is not None else BUNDLE_DICT)
    return evaluate(request, bundle, budget_state="attempts 0/3", task_scope=scope)


def dispatch(
    mediator: RepositoryMediator,
    request: ToolCallRequest,
    decision: PolicyDecision,
    scope: TaskScope | None,
    *,
    evaluated: ToolCallRequest | None = None,
) -> ExecutionResult:
    parent = build_record(evaluated or request, decision)
    operation_id = OperationIntent.issue(
        mediator.repository, decision.request_fingerprint, parent.record_id, scope
    )
    return mediator.execute(request, decision, scope, operation_id=operation_id)


def test_create_executes_and_writes_exact_content(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "hello\n"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.EXECUTED
    assert (tmp_path / "docs/new.txt").read_bytes() == b"hello\n"
    assert result.content_hash == "sha256:" + hashlib.sha256(b"hello\n").hexdigest()
    assert result.size == 6


def test_write_then_read_roundtrip_preserves_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opens: list[tuple[str, int, int | None]] = []
    real_open = os.open

    def track_open(
        path: str | Path, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        opens.append((str(path), flags, dir_fd))
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", track_open)
    (tmp_path / "docs").mkdir()
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    content = "  spaced, ünïcode, trailing space \n"
    create = make_request("repo.write_file", {"path": "docs/a.txt", "content": content})
    assert (
        dispatch(mediator, create, decide(create, scope), scope).status is ExecutionStatus.EXECUTED
    )
    write = make_request("repo.write_file", {"path": "docs/a.txt", "content": content + "v2"})
    assert dispatch(mediator, write, decide(write, scope), scope).status is ExecutionStatus.EXECUTED
    read = make_request("repo.read_file", {"path": "docs/a.txt"})
    result = dispatch(mediator, read, decide(read, scope), scope)
    assert result.status is ExecutionStatus.EXECUTED
    assert result.content == content + "v2"
    for segment in ("docs", "a.txt"):
        calls = [(flags, parent) for path, flags, parent in opens if path == segment]
        assert len(calls) == 3
        assert all(parent is not None and flags & os.O_NOFOLLOW for flags, parent in calls)
    create_flags, modify_flags, _ = [flags for path, flags, _ in opens if path == "a.txt"]
    assert create_flags & os.O_EXCL and create_flags & os.O_CREAT
    assert not modify_flags & os.O_CREAT


def test_denied_decision_is_rejected_before_any_access(tmp_path: Path) -> None:
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.create_file", {"path": "docs/new.txt", "content": "x"})
    empty_bundle = dict(BUNDLE_DICT, rules=[])
    decision = decide(request, scope, empty_bundle)
    result = dispatch(mediator, request, decision, scope)
    assert result.status is ExecutionStatus.NOT_ALLOWED
    assert not (tmp_path / "docs/new.txt").exists()


def test_fingerprint_mismatch_rejects_a_swapped_request(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    evaluated = make_request("repo.create_file", {"path": "docs/new.txt", "content": "approved"})
    decision = decide(evaluated, scope)
    swapped = make_request("repo.create_file", {"path": "docs/new.txt", "content": "swapped"})
    result = dispatch(mediator, swapped, decision, scope, evaluated=evaluated)
    assert result.status is ExecutionStatus.FINGERPRINT_MISMATCH
    assert not (tmp_path / "docs/new.txt").exists()


def test_scope_missing_and_mismatched(tmp_path: Path) -> None:
    mediator = RepositoryMediator(tmp_path)
    request = make_request("repo.read_file", {"path": "docs/a.txt"})
    unbound = decide(request, None)
    assert dispatch(mediator, request, unbound, None).status is ExecutionStatus.SCOPE_MISSING
    scope = make_scope()
    bound = decide(request, scope)
    other_scope = make_scope(dict(SCOPE_DICT, scope_id="scope-2"))
    assert dispatch(mediator, request, bound, other_scope).status is ExecutionStatus.SCOPE_MISMATCH
    assert dispatch(mediator, request, bound, None).status is ExecutionStatus.SCOPE_MISSING


@pytest.mark.parametrize(
    "bad_path", ["../escape.txt", "/abs.txt", "docs//a.txt", "docs/./a.txt", ""]
)
def test_invalid_paths_are_rejected(tmp_path: Path, bad_path: str) -> None:
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.read_file", {"path": bad_path})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.PATH_INVALID


def test_path_outside_scope_is_not_authorized(tmp_path: Path) -> None:
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.read_file", {"path": "secret.txt"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.PATH_NOT_AUTHORIZED


def test_create_permission_does_not_imply_modify(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/new.txt").write_text("existing", encoding="utf-8")
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.write_file", {"path": "docs/new.txt", "content": "overwrite"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.PATH_NOT_AUTHORIZED
    assert (tmp_path / "docs/new.txt").read_text(encoding="utf-8") == "existing"


def test_create_on_existing_target_conflicts(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/a.txt").write_text("existing", encoding="utf-8")
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.create_file", {"path": "docs/a.txt", "content": "new"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.TARGET_CONFLICT
    assert (tmp_path / "docs/a.txt").read_text(encoding="utf-8") == "existing"


def test_read_of_missing_target_conflicts(tmp_path: Path) -> None:
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.read_file", {"path": "docs/a.txt"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.TARGET_CONFLICT


def test_symlink_escape_is_a_containment_violation(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "repo"
    root.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation unavailable")
    scope = make_scope(
        dict(
            SCOPE_DICT,
            paths=[{"path": "link/evil.txt", "permissions": ["create"]}],
        )
    )
    mediator = RepositoryMediator(root)
    request = make_request("repo.create_file", {"path": "link/evil.txt", "content": "x"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.CONTAINMENT_VIOLATION
    assert not (outside / "evil.txt").exists()


def test_non_repository_tool_is_unsupported(tmp_path: Path) -> None:
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("metrics.read", {"path": "docs/a.txt"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.UNSUPPORTED_TOOL


def test_write_without_content_is_invalid_params(tmp_path: Path) -> None:
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    request = make_request("repo.write_file", {"path": "docs/a.txt"})
    result = dispatch(mediator, request, decide(request, scope), scope)
    assert result.status is ExecutionStatus.INVALID_PARAMS


def test_replay_token_difference_is_a_fingerprint_mismatch(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    evaluated = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="repo.create_file",
        params={"path": "docs/new.txt", "content": "x"},
        replay_token="tok-1",
    )
    decision = decide(evaluated, scope)
    presented = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="repo.create_file",
        params={"path": "docs/new.txt", "content": "x"},
        replay_token="tok-2",
    )
    result = dispatch(mediator, presented, decision, scope, evaluated=evaluated)
    assert result.status is ExecutionStatus.FINGERPRINT_MISMATCH
    assert not (tmp_path / "docs/new.txt").exists()


def test_missing_path_and_extra_params_are_invalid_params(tmp_path: Path) -> None:
    mediator = RepositoryMediator(tmp_path)
    scope = make_scope()
    missing = make_request("repo.read_file", {})
    assert dispatch(mediator, missing, decide(missing, scope), scope).status is (
        ExecutionStatus.INVALID_PARAMS
    )
    extra = make_request("repo.read_file", {"path": "docs/a.txt", "surprise": True})
    assert dispatch(mediator, extra, decide(extra, scope), scope).status is (
        ExecutionStatus.INVALID_PARAMS
    )
    non_string = make_request("repo.read_file", {"path": 42})
    assert dispatch(mediator, non_string, decide(non_string, scope), scope).status is (
        ExecutionStatus.INVALID_PARAMS
    )
