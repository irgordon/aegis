import hashlib
import json
from dataclasses import FrozenInstanceError

import pytest

from aegis.api import ToolCallRequest
from aegis.engine import PolicyBundle, evaluate
from aegis.evidence import EvidenceRecord, build_record, canonical_json

BUNDLE_DICT: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [
        {"tool": "metrics.read", "capability_class": "L0", "authority_tier": "T0"},
        {"tool": "draft.create", "capability_class": "L1", "authority_tier": "T1"},
        {
            "tool": "email.send_external",
            "capability_class": "L2",
            "authority_tier": "T1",
            "safer_path_rationale": "internal review queue approved this class of send",
        },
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


def make_request(tool: str, params: dict[str, object] | None = None) -> ToolCallRequest:
    return ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool=tool,
        params=params if params is not None else {},
    )


def record_for(tool: str, params: dict[str, object] | None = None) -> EvidenceRecord:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    request = make_request(tool, params)
    decision = evaluate(request, bundle, budget_state="attempts 0/3")
    return build_record(request, decision)


def test_t0_decision_record_is_complete_and_classified() -> None:
    record = record_for("metrics.read", {"query": "cpu"})
    assert record.classification_status == "classified"
    assert record.outcome == "allow"
    assert record.capability_class == "L0"
    assert record.authority_tier == "T0"
    assert record.task_id == "task-1"
    assert record.tool == "metrics.read"
    assert record.policy_version == "1.1"
    assert record.policy_hash == PolicyBundle.from_dict(BUNDLE_DICT).provenance.policy_hash
    assert record.policy_hash != BUNDLE_DICT["policy_hash"]
    assert record.policy_bundle_id == "bundle-7"
    assert record.signer_identity == "ian"
    assert record.deployed_at == "2026-12-08T00:00:00Z"
    assert record.provenance_environment == "production"


def test_t1_safer_path_record_preserves_rationale() -> None:
    record = record_for("email.send_external", {"to": "user@example.com"})
    assert record.outcome == "allow"
    assert record.authority_tier == "T1"
    assert "internal review queue approved this class of send" in record.explanation
    assert record.applicable_rule == "email.send_external"


def test_record_id_is_the_sha256_of_the_canonical_form() -> None:
    record = record_for("metrics.read", {"query": "cpu"})
    expected = "sha256:" + hashlib.sha256(record.canonical_bytes()).hexdigest()
    assert record.record_id == expected
    assert record.record_id.startswith("sha256:")
    assert len(record.record_id) == len("sha256:") + 64


def test_record_creation_is_deterministic() -> None:
    first = record_for("draft.create", {"title": "x"})
    second = record_for("draft.create", {"title": "x"})
    assert first == second
    assert first.record_id == second.record_id
    assert first.canonical_bytes() == second.canonical_bytes()


def test_param_key_order_does_not_change_the_record() -> None:
    first = record_for("metrics.read", {"a": 1, "b": {"y": 2, "x": 3}})
    second = record_for("metrics.read", {"b": {"x": 3, "y": 2}, "a": 1})
    assert first.record_id == second.record_id


@pytest.mark.parametrize(
    "tool,params",
    [
        ("metrics.read", {"query": "memory"}),
        ("draft.create", {"title": "x"}),
        ("unknown.tool", {}),
    ],
)
def test_any_content_change_changes_the_id(tool: str, params: dict[str, object]) -> None:
    baseline = record_for("metrics.read", {"query": "cpu"})
    changed = record_for(tool, params)
    assert changed.record_id != baseline.record_id


def test_pre_classification_denial_record_preserves_the_distinction() -> None:
    record = record_for("unknown.tool")
    assert record.classification_status == "pre_classification"
    assert record.outcome == "deny"
    assert record.capability_class == "UNCLASSIFIED"
    assert record.authority_tier == "UNASSIGNED"
    assert record.applicable_rule is None


def test_facts_and_explanation_are_separate_in_canonical_form() -> None:
    record = record_for("metrics.read", {"query": "cpu"})
    content = json.loads(record.canonical_bytes())
    assert set(content) == {"schema_version", "request", "decision", "provenance", "explanation"}
    assert content["explanation"] == record.explanation
    assert "explanation" not in content["decision"]


def test_optional_request_fields_are_explicit_nulls() -> None:
    record = record_for("metrics.read")
    content = json.loads(record.canonical_bytes())
    assert content["request"]["execution_id"] is None
    assert content["request"]["attempt_number"] is None
    assert content["request"]["idempotency_key"] is None


def test_record_is_immutable() -> None:
    record = record_for("metrics.read")
    with pytest.raises(FrozenInstanceError):
        record.__setattr__("outcome", "deny")


@pytest.mark.parametrize(
    "bad_params",
    [
        {"blob": b"bytes"},
        {"tags": {"a", "b"}},
        {"value": float("nan")},
        {"value": float("inf")},
        {1: "non-string key"},
        {"nested": [{"deep": object()}]},
    ],
)
def test_non_canonicalizable_params_fail_closed(bad_params: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        record_for("metrics.read", bad_params)


def test_canonical_json_sorts_and_compacts() -> None:
    assert canonical_json({"b": 1, "a": [2, {"d": 4, "c": 3}]}) == '{"a":[2,{"c":3,"d":4}],"b":1}'


def test_fingerprint_is_recomputable_from_the_record_projection() -> None:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    request = make_request("metrics.read", {"query": "cpu"})
    decision = evaluate(request, bundle, budget_state="attempts 0/3")
    record = build_record(request, decision)
    content = json.loads(record.canonical_bytes())
    recomputed = (
        "sha256:"
        + hashlib.sha256(
            ("aegis:request-fingerprint:v1\n" + canonical_json(content["request"])).encode("utf-8")
        ).hexdigest()
    )
    assert recomputed == decision.request_fingerprint


def test_record_binds_scope_and_replay_token() -> None:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    with_token = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="metrics.read",
        params={"query": "cpu"},
        replay_token="tok-9",
    )
    decision = evaluate(with_token, bundle, budget_state="attempts 0/3")
    record = build_record(with_token, decision)
    content = json.loads(record.canonical_bytes())
    assert content["schema_version"] == "3"
    assert content["decision"]["task_scope_id"] is None
    assert content["request"]["replay_token"] == "tok-9"
    recomputed = (
        "sha256:"
        + hashlib.sha256(
            ("aegis:request-fingerprint:v1\n" + canonical_json(content["request"])).encode("utf-8")
        ).hexdigest()
    )
    assert recomputed == decision.request_fingerprint
    request = make_request("metrics.read", {"query": "cpu"})
    with pytest.raises(ValueError, match="fingerprint"):
        build_record(request, decision)
    without_token = build_record(request, evaluate(request, bundle, budget_state="attempts 0/3"))
    assert json.loads(without_token.canonical_bytes())["request"]["replay_token"] is None
