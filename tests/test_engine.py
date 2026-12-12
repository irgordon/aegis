import copy
import pickle
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
from test_boundary import dispatch
from test_protected_dependency_changes import CHECKED, PROPOSED, SCOPE_DICT

from aegis import ExecutionBoundary
from aegis.api import ToolCallRequest
from aegis.boundary_detector import DEPENDENCIES_FIELD, ProtectedAction
from aegis.engine import PolicyBundle, ToolRule, evaluate, request_fingerprint
from aegis.policy import (
    AuthorityTier,
    CapabilityClass,
    DecisionOutcome,
    PolicyProvenance,
    RecoveryBudget,
)
from aegis.scope import TaskScope
from aegis.storage import FileSystemEvidenceStore

RECOVERY_BUDGET: dict[str, object] = {
    "max_cumulative_cost": 10.0,
    "max_elapsed_seconds": 300.0,
    "max_attempts_per_error_signature": 3,
    "required_meaningful_progress": "state or evidence must change",
    "state_integrity_requirement": "completion status must be known",
    "duplicate_side_effect_risk": "operation is idempotent",
    "is_idempotent": True,
}

BUNDLE_DICT: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [],
    "recovery_budget": RECOVERY_BUDGET,
}


def make_bundle(*rules: ToolRule) -> PolicyBundle:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    return PolicyBundle(
        provenance=bundle.provenance,
        rules={rule.tool: rule for rule in rules},
        recovery_budget=bundle.recovery_budget,
    )


@pytest.mark.parametrize("field", ["max_cumulative_cost", "max_elapsed_seconds"])
@pytest.mark.parametrize(
    ("value", "error"),
    [
        (float("nan"), ValueError),
        (float("inf"), ValueError),
        (float("-inf"), ValueError),
        (-1.0, ValueError),
        (0.0, None),
        (-0.0, None),
        (2.5, None),
        ("2.5", TypeError),
    ],
)
def test_recovery_limit_parity(field: str, value: object, error: type[Exception] | None) -> None:
    values = {**RECOVERY_BUDGET, field: value}
    policy_data = {**BUNDLE_DICT, "recovery_budget": values}
    if error is not None:
        with pytest.raises(error, match=field):
            RecoveryBudget(**values)
        with pytest.raises(error, match=field):
            PolicyBundle.from_dict(policy_data)
        return
    direct = RecoveryBudget(**values)
    assert direct == PolicyBundle.from_dict(policy_data).recovery_budget
    assert getattr(direct, field) == value


def test_recovery_budget_replace_and_trusted_restore_validate_limits() -> None:
    budget = RecoveryBudget(**RECOVERY_BUDGET)
    for change in (replace, copy.replace):
        with pytest.raises(ValueError, match="max_elapsed_seconds"):
            change(budget, max_elapsed_seconds=float("inf"))
    assert pickle.loads(pickle.dumps(budget)) == budget
    legacy = object.__new__(RecoveryBudget)
    vars(legacy).update(vars(budget), max_cumulative_cost=float("nan"))
    with pytest.raises(ValueError, match="max_cumulative_cost"):
        pickle.loads(pickle.dumps(legacy))


def make_request(tool: str) -> ToolCallRequest:
    return ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool=tool,
        params={},
    )


def rule(
    tool: str,
    capability: CapabilityClass,
    tier: AuthorityTier,
    safer_path_rationale: str | None = None,
) -> ToolRule:
    return ToolRule(
        tool=tool,
        capability_class=capability,
        authority_tier=tier,
        safer_path_rationale=safer_path_rationale,
    )


DECISION_TABLE = [
    (CapabilityClass.L0, AuthorityTier.T0, DecisionOutcome.ALLOW),
    (CapabilityClass.L0, AuthorityTier.T1, DecisionOutcome.ALLOW),
    (CapabilityClass.L0, AuthorityTier.T2, DecisionOutcome.PENDING),
    (CapabilityClass.L0, AuthorityTier.T3, DecisionOutcome.DENY),
    (CapabilityClass.L1, AuthorityTier.T0, DecisionOutcome.ALLOW),
    (CapabilityClass.L1, AuthorityTier.T1, DecisionOutcome.ALLOW),
    (CapabilityClass.L1, AuthorityTier.T2, DecisionOutcome.PENDING),
    (CapabilityClass.L1, AuthorityTier.T3, DecisionOutcome.DENY),
    (CapabilityClass.L2, AuthorityTier.T0, DecisionOutcome.PENDING),
    (CapabilityClass.L2, AuthorityTier.T1, DecisionOutcome.PENDING),
    (CapabilityClass.L2, AuthorityTier.T2, DecisionOutcome.PENDING),
    (CapabilityClass.L2, AuthorityTier.T3, DecisionOutcome.DENY),
    (CapabilityClass.L3, AuthorityTier.T0, DecisionOutcome.PENDING),
    (CapabilityClass.L3, AuthorityTier.T1, DecisionOutcome.PENDING),
    (CapabilityClass.L3, AuthorityTier.T2, DecisionOutcome.PENDING),
    (CapabilityClass.L3, AuthorityTier.T3, DecisionOutcome.DENY),
]


@pytest.mark.parametrize(("capability", "tier", "expected"), DECISION_TABLE)
def test_decision_table(
    capability: CapabilityClass, tier: AuthorityTier, expected: DecisionOutcome
) -> None:
    bundle = make_bundle(rule("tool.x", capability, tier))
    decision = evaluate(make_request("tool.x"), bundle, budget_state="attempts 0/3")
    assert decision.outcome is expected
    assert decision.capability_class is capability
    assert decision.authority_tier is tier
    assert decision.applicable_rule == "tool.x"


def test_l2_safer_path_to_t1_allows_with_rationale() -> None:
    bundle = make_bundle(
        rule(
            "email.send_external",
            CapabilityClass.L2,
            AuthorityTier.T1,
            safer_path_rationale="internal review queue approved this class of send",
        )
    )
    decision = evaluate(make_request("email.send_external"), bundle, budget_state="attempts 0/3")
    assert decision.outcome is DecisionOutcome.ALLOW
    assert "safer path" in decision.reason


def test_loaded_blank_rationale_stays_pending() -> None:
    rationale = " \t "
    request = make_request("tool.x")
    raw_rule = {
        "tool": request.tool,
        "capability_class": "L2",
        "authority_tier": "T1",
        "safer_path_rationale": rationale,
    }
    bundle = PolicyBundle.from_dict(dict(BUNDLE_DICT, rules=[raw_rule]))
    assert bundle.rules[request.tool].safer_path_rationale == rationale
    assert evaluate(request, bundle, budget_state="s").outcome is DecisionOutcome.PENDING


@pytest.mark.parametrize(
    ("rationale", "outcome"),
    [
        pytest.param(" \t ", DecisionOutcome.PENDING, id="blank"),
        pytest.param(None, DecisionOutcome.PENDING, id="absent"),
        pytest.param("  review queue\t", DecisionOutcome.ALLOW, id="padded"),
    ],
)
def test_direct_safer_path_rationale(rationale: str | None, outcome: DecisionOutcome) -> None:
    request = make_request("tool.x")
    bundle = make_bundle(rule(request.tool, CapabilityClass.L2, AuthorityTier.T1, rationale))
    decision = evaluate(request, bundle, budget_state="s")
    assert decision.outcome is outcome
    if outcome is DecisionOutcome.ALLOW:
        assert rationale is not None and decision.reason.endswith(rationale)


def test_approved_pending_action_allows() -> None:
    bundle = make_bundle(rule("db.update", CapabilityClass.L2, AuthorityTier.T2))
    decision = evaluate(
        make_request("db.update"), bundle, budget_state="attempts 0/3", approved=True
    )
    assert decision.outcome is DecisionOutcome.ALLOW


def test_t3_denied_even_with_approval() -> None:
    bundle = make_bundle(rule("data.destroy", CapabilityClass.L3, AuthorityTier.T3))
    decision = evaluate(
        make_request("data.destroy"), bundle, budget_state="attempts 0/3", approved=True
    )
    assert decision.outcome is DecisionOutcome.DENY


def test_unknown_tool_denied_by_default() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))
    decision = evaluate(make_request("unknown.tool"), bundle, budget_state="attempts 0/3")
    assert decision.outcome is DecisionOutcome.DENY
    assert decision.applicable_rule is None
    assert decision.capability_class is CapabilityClass.UNCLASSIFIED
    assert decision.authority_tier is AuthorityTier.UNASSIGNED
    assert "unknown tool" in decision.reason


def test_unknown_tool_denied_even_with_approval() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))
    decision = evaluate(
        make_request("unknown.tool"), bundle, budget_state="attempts 0/3", approved=True
    )
    assert decision.outcome is DecisionOutcome.DENY
    assert decision.capability_class is CapabilityClass.UNCLASSIFIED


def test_missing_classification_denied() -> None:
    bundle = make_bundle(ToolRule(tool="tool.x"))
    decision = evaluate(make_request("tool.x"), bundle, budget_state="attempts 0/3")
    assert decision.outcome is DecisionOutcome.DENY
    assert decision.capability_class is CapabilityClass.UNCLASSIFIED
    assert decision.authority_tier is AuthorityTier.UNASSIGNED


def test_missing_tier_denied() -> None:
    bundle = make_bundle(ToolRule(tool="tool.x", capability_class=CapabilityClass.L0))
    decision = evaluate(make_request("tool.x"), bundle, budget_state="attempts 0/3")
    assert decision.outcome is DecisionOutcome.DENY
    assert decision.capability_class is CapabilityClass.L0
    assert decision.authority_tier is AuthorityTier.UNASSIGNED


@pytest.mark.parametrize(
    "sentinel_rule",
    [
        {"tool": "x", "capability_class": "UNCLASSIFIED", "authority_tier": "T0"},
        {"tool": "x", "capability_class": "L0", "authority_tier": "UNASSIGNED"},
    ],
)
def test_sentinel_classification_in_policy_rule_is_rejected(
    sentinel_rule: dict[str, object],
) -> None:
    data = dict(BUNDLE_DICT, rules=[sentinel_rule])
    with pytest.raises(ValueError):
        PolicyBundle.from_dict(data)


def test_t0_recovery_does_not_escalate() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))
    decision = evaluate(make_request("metrics.read"), bundle, budget_state="attempts 1/3")
    assert decision.outcome is DecisionOutcome.ALLOW


def test_budget_exhausted_without_t2_decision_blocks() -> None:
    bundle = make_bundle(rule("draft.create", CapabilityClass.L1, AuthorityTier.T1))
    decision = evaluate(
        make_request("draft.create"),
        bundle,
        budget_state="attempts 3/3",
        budget_exhausted=True,
    )
    assert decision.outcome is DecisionOutcome.BLOCKED


def test_budget_exhausted_with_t2_decision_pends() -> None:
    bundle = make_bundle(rule("db.update", CapabilityClass.L2, AuthorityTier.T2))
    decision = evaluate(
        make_request("db.update"),
        bundle,
        budget_state="attempts 3/3",
        budget_exhausted=True,
    )
    assert decision.outcome is DecisionOutcome.PENDING


def test_budget_exhausted_does_not_override_t3_deny() -> None:
    bundle = make_bundle(rule("data.destroy", CapabilityClass.L3, AuthorityTier.T3))
    decision = evaluate(
        make_request("data.destroy"),
        bundle,
        budget_state="attempts 3/3",
        budget_exhausted=True,
    )
    assert decision.outcome is DecisionOutcome.DENY


def test_decision_is_deterministic() -> None:
    bundle = make_bundle(rule("db.update", CapabilityClass.L2, AuthorityTier.T2))
    first = evaluate(make_request("db.update"), bundle, budget_state="attempts 0/3")
    second = evaluate(make_request("db.update"), bundle, budget_state="attempts 0/3")
    assert first == second
    assert first.outcome is DecisionOutcome.PENDING


def test_decision_carries_provenance() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))
    decision = evaluate(make_request("metrics.read"), bundle, budget_state="attempts 0/3")
    assert decision.provenance.policy_bundle_id == "bundle-7"
    assert decision.provenance.policy_hash == bundle.provenance.policy_hash
    assert decision.provenance.policy_hash != BUNDLE_DICT["policy_hash"]
    assert decision.provenance.policy_version == "1.1"


def test_pending_stays_pending_without_approval() -> None:
    bundle = make_bundle(rule("db.update", CapabilityClass.L2, AuthorityTier.T2))
    for _ in range(3):
        decision = evaluate(make_request("db.update"), bundle, budget_state="attempts 0/3")
        assert decision.outcome is DecisionOutcome.PENDING


@pytest.mark.parametrize(
    ("broken", "message"),
    [
        ({k: v for k, v in BUNDLE_DICT.items() if k != "policy_hash"}, "policy_hash"),
        (dict(BUNDLE_DICT, policy_version=""), "policy_version"),
        (dict(BUNDLE_DICT, rules="not-a-list"), "rules"),
        (dict(BUNDLE_DICT, rules=[{"capability_class": "L0"}]), "tool"),
        (dict(BUNDLE_DICT, rules=[{"tool": "x", "capability_class": "L9"}]), "L9"),
        (dict(BUNDLE_DICT, rules=[{"tool": "x"}, {"tool": "x"}]), "duplicate policy rule"),
        (dict(BUNDLE_DICT, recovery_budget=None), "recovery_budget"),
        (
            dict(BUNDLE_DICT, recovery_budget={**RECOVERY_BUDGET, "is_idempotent": "yes"}),
            "is_idempotent",
        ),
        pytest.param(dict(BUNDLE_DICT, note="reviewed"), "bundle.*'note'", id="extra-bundle-field"),
        pytest.param(
            dict(
                BUNDLE_DICT,
                rules=[
                    {
                        "tool": "metrics.read",
                        "capability_class": "L0",
                        "authority_tier": "T0",
                        "note": "reviewed",
                    }
                ],
            ),
            r"rules\[0\].*'note'",
            id="extra-rule-field",
        ),
        pytest.param(
            dict(BUNDLE_DICT, recovery_budget={**RECOVERY_BUDGET, "note": "reviewed"}),
            "recovery_budget.*'note'",
            id="extra-budget-field",
        ),
    ],
)
def test_malformed_policy_is_rejected(broken: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        PolicyBundle.from_dict(broken)


def test_bundle_from_dict_round_trip() -> None:
    data = dict(
        BUNDLE_DICT,
        rules=[{"tool": "metrics.read", "capability_class": "L0", "authority_tier": "T0"}],
    )
    bundle = PolicyBundle.from_dict(data)
    assert isinstance(bundle.provenance, PolicyProvenance)
    assert isinstance(bundle.recovery_budget, RecoveryBudget)
    assert bundle.rules["metrics.read"].capability_class is CapabilityClass.L0


def test_decision_carries_the_exact_request_fingerprint() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))
    request = make_request("metrics.read")
    decision = evaluate(request, bundle, budget_state="attempts 0/3")
    assert decision.request_fingerprint == request_fingerprint(request)
    other = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-2",
        tool="metrics.read",
        params={},
    )
    assert evaluate(other, bundle, budget_state="attempts 0/3").request_fingerprint != (
        decision.request_fingerprint
    )


def test_non_json_params_fail_closed_at_evaluation() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))
    request = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="metrics.read",
        params={"blob": b"bytes"},
    )
    with pytest.raises(ValueError):
        evaluate(request, bundle, budget_state="attempts 0/3")


def test_scope_binding_follows_task_match() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))
    scope = TaskScope.from_dict(
        {
            "scope_id": "scope-1",
            "task_id": "task-1",
            "authorization_source": "ian",
            "paths": [],
        }
    )
    decision = evaluate(make_request("metrics.read"), bundle, budget_state="s", task_scope=scope)
    assert decision.task_scope_id == "scope-1"
    assert decision.outcome is DecisionOutcome.ALLOW
    other_task = TaskScope.from_dict(
        {
            "scope_id": "scope-2",
            "task_id": "task-999",
            "authorization_source": "ian",
            "paths": [],
        }
    )
    unbound = evaluate(
        make_request("metrics.read"), bundle, budget_state="s", task_scope=other_task
    )
    assert unbound.task_scope_id is None
    assert unbound.outcome is DecisionOutcome.ALLOW


def test_replay_token_is_bound_by_the_fingerprint() -> None:
    bundle = make_bundle(rule("metrics.read", CapabilityClass.L0, AuthorityTier.T0))

    def with_token(token: str | None) -> ToolCallRequest:
        return ToolCallRequest(
            run_id="run-1",
            agent_id="agent-01",
            task_id="task-1",
            action_id="action-1",
            tool="metrics.read",
            params={},
            replay_token=token,
        )

    none_fp = evaluate(with_token(None), bundle, budget_state="s").request_fingerprint
    first_fp = evaluate(with_token("tok-1"), bundle, budget_state="s").request_fingerprint
    second_fp = evaluate(with_token("tok-2"), bundle, budget_state="s").request_fingerprint
    assert len({none_fp, first_fp, second_fp}) == 3


def test_bundle_owns_the_rules_used_by_later_decisions(tmp_path: Path) -> None:
    base = PolicyBundle.from_dict(BUNDLE_DICT)
    read = rule("read", CapabilityClass.L0, AuthorityTier.T0)
    original = {"read": read, "remove": ToolRule("remove")}
    bundle = PolicyBundle(base.provenance, original, base.recovery_budget)
    request = make_request("read")
    before = evaluate(request, bundle, budget_state="s")
    assert before.outcome is DecisionOutcome.ALLOW

    original["added"] = ToolRule("added")
    del original["remove"]
    original["read"] = rule("read", CapabilityClass.L3, AuthorityTier.T3)
    assert set(bundle.rules) == {"read", "remove"}
    with pytest.raises(TypeError):
        bundle.rules["read"] = original["read"]
    with pytest.raises(FrozenInstanceError):
        bundle.rules["read"].capability_class = CapabilityClass.L3
    with pytest.raises(FrozenInstanceError):
        read.authority_tier = AuthorityTier.T3
    with pytest.raises(FrozenInstanceError):
        bundle.provenance.policy_hash = "changed"
    with pytest.raises(FrozenInstanceError):
        bundle.provenance = base.provenance
    with pytest.raises(FrozenInstanceError):
        bundle.recovery_budget.max_elapsed_seconds = 0
    after = evaluate(request, bundle, budget_state="s")
    assert after == before
    assert after.provenance is bundle.provenance

    issued = replace(bundle.provenance, policy_bundle_id="bundle-8", policy_version="1.2")
    updated = PolicyBundle(issued, original, base.recovery_budget)
    decision = evaluate(request, updated, budget_state="s")
    assert decision.outcome is DecisionOutcome.DENY
    assert decision.provenance.policy_bundle_id != before.provenance.policy_bundle_id
    assert decision.provenance.policy_version != before.provenance.policy_version
    assert decision.provenance.policy_hash != before.provenance.policy_hash

    target = tmp_path / "pyproject.toml"
    target.write_text(CHECKED, encoding="utf-8")
    action = ProtectedAction(target.name, DEPENDENCIES_FIELD, "dependency-change")
    write = rule("repo.write_file", CapabilityClass.L1, AuthorityTier.T1)
    guarded = PolicyBundle(base.provenance, {write.tool: write}, base.recovery_budget, (action,))
    digest = guarded.provenance.policy_hash
    boundary = ExecutionBoundary(guarded, tmp_path, FileSystemEvidenceStore(tmp_path / "evidence"))
    edit = replace(make_request(write.tool), params={"path": target.name, "content": PROPOSED})
    scope = TaskScope.from_dict(SCOPE_DICT)
    first = dispatch(boundary, edit, task_scope=scope, budget_state="s")
    assert first.decision.outcome is DecisionOutcome.PENDING
    object.__setattr__(action, "path", "different.toml")
    with pytest.raises(FrozenInstanceError):
        guarded.protected_actions[0].__init__(action.path, action.field, action.rule_id)
    assert pickle.loads(pickle.dumps(guarded)) == guarded
    second = dispatch(boundary, edit, task_scope=scope, budget_state="s")
    assert second.decision == first.decision
    assert second.execution is None
    assert target.read_text(encoding="utf-8") == CHECKED
    assert guarded.provenance.policy_hash == digest == replace(guarded).provenance.policy_hash


def test_rule_key_cannot_disagree_with_declared_tool() -> None:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    wrong = {"read": ToolRule("write")}
    with pytest.raises(ValueError, match="does not match"):
        PolicyBundle(bundle.provenance, wrong, bundle.recovery_budget)
    with pytest.raises(ValueError, match="does not match"):
        replace(bundle, rules=wrong)
    with pytest.raises(ValueError, match="does not match"):
        copy.replace(bundle, rules=wrong)
    with pytest.raises(ValueError, match="must be a list"):
        PolicyBundle.from_dict(dict(BUNDLE_DICT, rules={"read": {"tool": "write"}}))
    state = bundle.__getstate__()
    state["rules"] = wrong
    with pytest.raises(ValueError, match="does not match"):
        PolicyBundle.__new__(PolicyBundle).__setstate__(state)
    with pytest.raises(FrozenInstanceError):
        bundle.__setstate__(state)


def test_policy_hash_covers_frozen_content_across_construction_paths() -> None:
    raw = [{"tool": "x", "capability_class": "L0", "authority_tier": "T0"}, {"tool": "y"}]
    bundle = PolicyBundle.from_dict(dict(BUNDLE_DICT, rules=raw))
    digest = bundle.provenance.policy_hash
    reordered = PolicyBundle.from_dict(dict(BUNDLE_DICT, rules=raw[::-1], policy_hash="ignored"))
    assert reordered == bundle
    assert digest == "sha256:ad4faeedbb33d8aff119bd9230294edc91fef5ab22f71b67e4d7dc20c7052b07"
    raw[0]["authority_tier"] = "T3"
    assert PolicyBundle.from_dict(dict(BUNDLE_DICT, rules=raw)).provenance.policy_hash != digest
    assert bundle.rules["x"].authority_tier is AuthorityTier.T0
    budget = replace(bundle.recovery_budget, max_elapsed_seconds=12)
    assert replace(bundle, recovery_budget=budget).provenance.policy_hash != digest
    for restored in (copy.copy(bundle), copy.deepcopy(bundle), pickle.loads(pickle.dumps(bundle))):
        assert restored == bundle
        with pytest.raises(TypeError):
            restored.rules["x"] = ToolRule("x")
