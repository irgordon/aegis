from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace

from aegis.fsm import State
from aegis.orchestrator import (
    ReceiptObservation,
    SuspensionCheckpoint,
    SuspensionOutcome,
    suspend_expired_escalation,
)
from aegis.policy import AuthorityTier


class ControlledStore:
    def __init__(self) -> None:
        self.checkpoint = SuspensionCheckpoint(
            "run-1",
            "esc-1",
            "1",
            State.PENDING_HITL,
            AuthorityTier.T2,
            "suspend and preserve state",
            "2026-12-09T12:00:00+00:00",
        )
        self.context = {
            "task_id": "task-1",
            "action_id": "action-1",
            "execution_id": "exec-1",
            "last_tool": "repo.write_file",
            "last_params": {"path": "docs/a", "content": "exact\n"},
            "replay_token": "token-1",
            "attempt_number": 2,
            "policy_bundle_id": "bundle-1",
            "approval_id": "approval-1",
            "recovery_budget_state": "s",
            "evidence_refs": ["evidence-1"],
            "extension": {"future": [1, 2]},
        }
        self.receipt_time: str | None = None
        self.writes = 0
        self.before_update: Callable[[ControlledStore], None] | None = None
        self.lose_ack = False
        self.readable = True

    def read_checkpoint(self, run_id: str) -> SuspensionCheckpoint | None:
        if not self.readable:
            raise OSError("authoritative read unavailable")
        return self.checkpoint if self.checkpoint.run_id == run_id else None

    def compare_and_set_state(
        self, *, run_id: str, escalation_id: str, revision: str, expected: State, target: State
    ) -> bool:
        self.writes += 1
        if self.before_update:
            self.before_update(self)
        row = self.checkpoint
        if (row.run_id, row.escalation_id, row.revision, row.state) != (
            run_id,
            escalation_id,
            revision,
            expected,
        ):
            return False
        self.checkpoint = replace(row, state=target, revision=str(int(revision) + 1))
        if self.lose_ack:
            self.readable = False
            raise OSError("acknowledgment lost")
        return True

    def observe(self) -> ReceiptObservation:
        row = self.checkpoint
        return ReceiptObservation(
            row.run_id, row.escalation_id, row.revision, "2026-12-09T12:05:00Z", self.receipt_time
        )


def expire(store: ControlledStore, observation: ReceiptObservation | None) -> SuspensionOutcome:
    return suspend_expired_escalation(
        store, run_id="run-1", escalation_id="esc-1", observation=observation
    )


def test_confirmed_expiry_preserves_the_checkpoint() -> None:
    store = ControlledStore()
    before, context = store.checkpoint, deepcopy(store.context)
    assert expire(store, store.observe()) is SuspensionOutcome.SUSPENDED
    assert store.checkpoint == replace(before, state=State.SUSPENDED, revision="2")
    assert store.context == context
    assert store.writes == 1


def test_timely_receipt_with_late_evaluation_stays_pending() -> None:
    store = ControlledStore()
    store.receipt_time = "2026-12-09T11:59:00Z"
    assert expire(store, store.observe()) is SuspensionOutcome.PENDING
    assert store.checkpoint.state is State.PENDING_HITL and store.writes == 0


def test_duplicate_delivery_recognizes_the_same_suspension() -> None:
    store = ControlledStore()
    original = store.observe()
    assert expire(store, original) is SuspensionOutcome.SUSPENDED
    committed = store.checkpoint
    assert expire(store, original) is SuspensionOutcome.SUSPENDED
    assert store.checkpoint == committed and store.writes == 1


def test_stale_absence_cannot_overwrite_newer_facts() -> None:
    def receive_approval(store: ControlledStore) -> None:
        store.receipt_time = "2026-12-09T11:59:00Z"
        store.checkpoint = replace(store.checkpoint, revision="2")

    def replace_escalation(store: ControlledStore) -> None:
        store.checkpoint = replace(store.checkpoint, revision="2", escalation_id="esc-2")

    for change in (receive_approval, replace_escalation):
        store = ControlledStore()
        original = store.observe()
        store.before_update = change
        assert expire(store, original) is SuspensionOutcome.DECLINED
        assert store.checkpoint.state is State.PENDING_HITL and store.checkpoint.revision == "2"
        if change is receive_approval:
            assert store.receipt_time == "2026-12-09T11:59:00Z"
        else:
            assert store.checkpoint.escalation_id == "esc-2"
        assert store.writes == 1


def test_unavailable_observation_and_unconfirmed_write_decline() -> None:
    store = ControlledStore()
    assert expire(store, None) is SuspensionOutcome.DECLINED
    assert store.writes == 0
    observation = store.observe()
    store.lose_ack = True
    assert expire(store, observation) is SuspensionOutcome.DECLINED
    assert store.writes == 1
    store.readable = True
    assert expire(store, observation) is SuspensionOutcome.SUSPENDED
    assert store.writes == 1
