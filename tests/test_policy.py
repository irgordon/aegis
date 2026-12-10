import pytest

from aegis.policy import (
    AuthorityTier,
    CapabilityClass,
    DecisionOutcome,
    PolicyDecision,
    PolicyProvenance,
    RecoveryBudget,
)

FINGERPRINT = "sha256:" + "0" * 64


def make_provenance() -> PolicyProvenance:
    return PolicyProvenance(
        policy_version="1.1",
        policy_hash="sha256:abc",
        policy_bundle_id="bundle-7",
        signer_identity="ian",
        deployed_at="2026-12-08T00:00:00Z",
        environment="production",
    )


def make_budget() -> RecoveryBudget:
    return RecoveryBudget(
        max_cumulative_cost=10.0,
        max_elapsed_seconds=300.0,
        max_attempts_per_error_signature=3,
        required_meaningful_progress="state or evidence must change",
        state_integrity_requirement="completion status must be known",
        duplicate_side_effect_risk="operation is idempotent",
        is_idempotent=True,
    )


def test_capability_classes_and_tiers_are_distinct_scales() -> None:
    classified_classes = [c for c in CapabilityClass if c is not CapabilityClass.UNCLASSIFIED]
    classified_tiers = [t for t in AuthorityTier if t is not AuthorityTier.UNASSIGNED]
    assert [c.value for c in classified_classes] == ["L0", "L1", "L2", "L3"]
    assert [t.value for t in classified_tiers] == ["T0", "T1", "T2", "T3"]


def test_sentinels_are_not_l3_or_t3() -> None:
    assert CapabilityClass.UNCLASSIFIED is not CapabilityClass.L3
    assert AuthorityTier.UNASSIGNED is not AuthorityTier.T3
    assert CapabilityClass.UNCLASSIFIED.value != CapabilityClass.L3.value
    assert AuthorityTier.UNASSIGNED.value != AuthorityTier.T3.value


def test_sentinel_decision_must_be_a_denial() -> None:
    decision = PolicyDecision(
        outcome=DecisionOutcome.DENY,
        reason="unknown tool, denied by default",
        capability_class=CapabilityClass.UNCLASSIFIED,
        authority_tier=AuthorityTier.UNASSIGNED,
        recovery_budget_state="attempts 0/3",
        provenance=make_provenance(),
        request_fingerprint=FINGERPRINT,
    )
    assert decision.outcome is DecisionOutcome.DENY
    for outcome in (DecisionOutcome.ALLOW, DecisionOutcome.PENDING, DecisionOutcome.BLOCKED):
        with pytest.raises(ValueError):
            PolicyDecision(
                outcome=outcome,
                reason="must not be constructible",
                capability_class=CapabilityClass.UNCLASSIFIED,
                authority_tier=AuthorityTier.UNASSIGNED,
                recovery_budget_state="attempts 0/3",
                provenance=make_provenance(),
                request_fingerprint=FINGERPRINT,
            )


def test_provenance_requires_every_field() -> None:
    with pytest.raises(ValueError):
        PolicyProvenance(
            policy_version="1.1",
            policy_hash="",
            policy_bundle_id="bundle-7",
            signer_identity="ian",
            deployed_at="2026-12-08T00:00:00Z",
            environment="production",
        )


def test_recovery_budget_requires_all_spec_fields() -> None:
    budget = make_budget()
    assert budget.max_attempts_per_error_signature == 3
    with pytest.raises(ValueError):
        RecoveryBudget(
            max_cumulative_cost=10.0,
            max_elapsed_seconds=300.0,
            max_attempts_per_error_signature=0,
            required_meaningful_progress="state must change",
            state_integrity_requirement="known",
            duplicate_side_effect_risk="idempotent",
            is_idempotent=True,
        )


def test_decision_carries_reason_tier_class_and_provenance() -> None:
    decision = PolicyDecision(
        outcome=DecisionOutcome.PENDING,
        reason="L2 requires human approval",
        capability_class=CapabilityClass.L2,
        authority_tier=AuthorityTier.T2,
        recovery_budget_state="attempts 0/3",
        provenance=make_provenance(),
        request_fingerprint=FINGERPRINT,
        applicable_rule="risk_matrix:email.send_external",
    )
    assert decision.outcome is DecisionOutcome.PENDING
    assert decision.provenance.policy_bundle_id == "bundle-7"


def test_decision_without_reason_is_rejected() -> None:
    with pytest.raises(ValueError):
        PolicyDecision(
            outcome=DecisionOutcome.DENY,
            reason="",
            capability_class=CapabilityClass.L0,
            authority_tier=AuthorityTier.T0,
            recovery_budget_state="attempts 0/3",
            provenance=make_provenance(),
            request_fingerprint=FINGERPRINT,
        )


def test_decision_requires_a_valid_fingerprint() -> None:
    with pytest.raises(ValueError):
        PolicyDecision(
            outcome=DecisionOutcome.DENY,
            reason="no fingerprint",
            capability_class=CapabilityClass.L0,
            authority_tier=AuthorityTier.T0,
            recovery_budget_state="attempts 0/3",
            provenance=make_provenance(),
            request_fingerprint="not-a-fingerprint",
        )
