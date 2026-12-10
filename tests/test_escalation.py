import pytest

from aegis.api import ToolCallRequest
from aegis.engine import PolicyBundle, evaluate
from aegis.escalation import build_escalation, is_escalation_expired
from aegis.policy import PolicyDecision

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

DEADLINE = "2026-12-09T00:00:00Z"
BEFORE = "2026-12-08T23:59:59.999999Z"
AFTER = "2026-12-09T00:00:00.000001Z"


def pending_decision(
    budget_exhausted: bool = False,
) -> tuple[PolicyBundle, ToolCallRequest, PolicyDecision]:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    request = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="repo.write_file",
        params={"path": "docs/a.txt", "content": "v1"},
    )
    decision = evaluate(
        request, bundle, budget_state="attempts 0/3", budget_exhausted=budget_exhausted
    )
    assert decision.outcome.value == "pending"
    return bundle, request, decision


def test_all_nine_fields_assembled_for_a_pending_decision() -> None:
    bundle, request, decision = pending_decision()
    assembled = build_escalation(request, decision, bundle, deadline=DEADLINE)
    e = assembled.escalation
    for value in (
        e.trigger,
        e.evidence,
        e.decision,
        e.options,
        e.recommendation,
        e.impact,
        e.reversibility,
        e.default_action,
        e.deadline,
    ):
        assert isinstance(value, str) and value
    assert e.default_action == "suspend and preserve state"
    assert e.deadline == DEADLINE
    assert assembled.request_fingerprint == decision.request_fingerprint
    assert decision.request_fingerprint in e.evidence


def test_budget_exhausted_pending_recommendation_states_the_fact() -> None:
    bundle, request, decision = pending_decision(budget_exhausted=True)
    assembled = build_escalation(request, decision, bundle, deadline=DEADLINE)
    assert "budget is exhausted" in assembled.escalation.recommendation


def test_assembly_is_deterministic_and_fingerprint_bound() -> None:
    bundle, request, decision = pending_decision()
    first = build_escalation(request, decision, bundle, deadline=DEADLINE)
    second = build_escalation(request, decision, bundle, deadline=DEADLINE)
    assert first.escalation_id == second.escalation_id
    for spelling, digest in (
        (DEADLINE, "f451328524407fbcc04f95d969014bbcae801e19ec446c299774abb1c61445ac"),
        (
            "2026-12-09T00:00:00+00:00",
            "2924f17ada3c741c4a39288c6a134bb0b5c785d573da2d10e4f1fb721fcc50dc",
        ),
        (
            "2000-02-29T12:34:56.1Z",
            "7373cadd34a70ed88bf33ebe5522e390da3f7a882844bad3d01d87694907a821",
        ),
        (
            "2000-02-29T12:34:56.100000+00:00",
            "b0081aaf3e5bfb6a19339fa1badf435671028b07f2af154d00d4100dbf5305f3",
        ),
    ):
        assembled = build_escalation(request, decision, bundle, deadline=spelling)
        assert assembled.escalation.deadline == spelling
        assert assembled.escalation_id == "sha256:" + digest
    other_request = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-2",
        tool="repo.write_file",
        params={"path": "docs/a.txt", "content": "v1"},
    )
    other = evaluate(other_request, bundle, budget_state="attempts 0/3")
    third = build_escalation(other_request, other, bundle, deadline=DEADLINE)
    assert third.escalation_id != first.escalation_id
    with pytest.raises(ValueError, match="request"):
        build_escalation(other_request, decision, bundle, deadline=DEADLINE)
    other_bundle = PolicyBundle.from_dict(
        dict(BUNDLE_DICT, policy_bundle_id="bundle-8", policy_version="1.2")
    )
    assert other_bundle.provenance.policy_hash != bundle.provenance.policy_hash
    with pytest.raises(ValueError, match="provenance"):
        build_escalation(request, decision, other_bundle, deadline=DEADLINE)


def test_missing_sources_fail_closed() -> None:
    bundle, request, decision = pending_decision()
    with pytest.raises(ValueError, match="deadline"):
        build_escalation(request, decision, bundle)
    for invalid in (
        "",
        float("nan"),
        "tomorrow",
        "2026-12-09T00:00:00",
        "2026-12-09T00:00:00+01:00",
        "2026-02-29T00:00:00Z",
        "2026-12-09T00:00:00.1234567Z",
        "2026-12-09T00:00:00z",
        "2026-12-09 00:00:00Z",
        "2026-12-09T00:00:00+0000",
    ):
        with pytest.raises(ValueError, match="deadline"):
            build_escalation(request, decision, bundle, deadline=invalid)
    allowed = evaluate(
        ToolCallRequest(
            run_id="run-1",
            agent_id="agent-01",
            task_id="task-1",
            action_id="action-3",
            tool="repo.read_file",
            params={"path": "docs/a.txt"},
        ),
        bundle,
        budget_state="attempts 0/3",
    )
    with pytest.raises(ValueError):
        build_escalation(request, allowed, bundle, deadline=DEADLINE)


@pytest.mark.parametrize(
    ("receipt_time", "expected"),
    [
        pytest.param(BEFORE, False, id="timely-receipt"),
        pytest.param(AFTER, True, id="late-receipt"),
        pytest.param(None, True, id="confirmed-absence"),
        pytest.param("2026-12-09T00:00:00.000000+00:00", False, id="receipt-at-deadline"),
    ],
)
def test_expiry_after_deadline(receipt_time: str | None, expected: bool) -> None:
    assert (
        is_escalation_expired(DEADLINE, receipt_time=receipt_time, evaluation_time=AFTER)
        is expected
    )


def test_absence_before_or_at_deadline_keeps_window_open() -> None:
    for evaluation_time in (BEFORE, DEADLINE):
        assert not is_escalation_expired(
            DEADLINE, receipt_time=None, evaluation_time=evaluation_time
        )


def test_invalid_or_future_receipt_is_rejected() -> None:
    for receipt_time in ("invalid", AFTER):
        with pytest.raises(ValueError, match="receipt_time"):
            is_escalation_expired(DEADLINE, receipt_time=receipt_time, evaluation_time=DEADLINE)


def test_malformed_evaluation_time_is_rejected() -> None:
    with pytest.raises(ValueError, match="evaluation_time"):
        is_escalation_expired(DEADLINE, receipt_time=BEFORE, evaluation_time="invalid")


def test_missing_evaluation_time_stops_expiry_determination() -> None:
    with pytest.raises(ValueError, match="evaluation_time"):
        is_escalation_expired(DEADLINE, receipt_time=None)
