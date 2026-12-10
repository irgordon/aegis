"""Orchestrator-side suspension of an expired T2 escalation (ADR-0026)."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from aegis.escalation import is_escalation_expired
from aegis.fsm import State, transition
from aegis.policy import AuthorityTier


class SuspensionOutcome(StrEnum):
    SUSPENDED = "suspended"
    PENDING = "pending"
    DECLINED = "declined"


@dataclass(frozen=True)
class SuspensionCheckpoint:
    run_id: str
    escalation_id: str
    revision: str
    state: State
    authority_tier: AuthorityTier
    default_action: str
    deadline: str


@dataclass(frozen=True)
class ReceiptObservation:
    run_id: str
    escalation_id: str
    revision: str
    evaluation_time: str
    receipt_time: str | None


class CheckpointStore(Protocol):
    def read_checkpoint(self, run_id: str) -> SuspensionCheckpoint | None:
        """Return an authoritative projection of the current durable checkpoint."""
        ...

    def compare_and_set_state(
        self, *, run_id: str, escalation_id: str, revision: str, expected: State, target: State
    ) -> bool:
        """Atomically match all guards, including receipt revision, and update only state.

        Preserve all other payload fields and advance the revision. Return True only
        after durable commit. An adapter unable to honor the guards must decline.
        """
        ...


def _read_checkpoint(
    store: CheckpointStore, run_id: str, escalation_id: str
) -> SuspensionCheckpoint | None:
    try:
        checkpoint = store.read_checkpoint(run_id)
    except Exception:
        return None
    if (
        not isinstance(checkpoint, SuspensionCheckpoint)
        or not run_id
        or not escalation_id
        or checkpoint.run_id != run_id
        or checkpoint.escalation_id != escalation_id
        or not checkpoint.revision
        or checkpoint.authority_tier is not AuthorityTier.T2
        or checkpoint.default_action != "suspend and preserve state"
    ):
        return None
    return checkpoint


def suspend_expired_escalation(
    store: CheckpointStore,
    *,
    run_id: str,
    escalation_id: str,
    observation: ReceiptObservation | None,
) -> SuspensionOutcome:
    """Apply the recorded default using a receipt observation as of its evaluation time."""
    checkpoint = _read_checkpoint(store, run_id, escalation_id)
    if checkpoint is None:
        return SuspensionOutcome.DECLINED
    if checkpoint.state is State.SUSPENDED:
        return SuspensionOutcome.SUSPENDED
    if (
        checkpoint.state is not State.PENDING_HITL
        or not isinstance(observation, ReceiptObservation)
        or observation.run_id != run_id
        or observation.escalation_id != escalation_id
        or observation.revision != checkpoint.revision
    ):
        return SuspensionOutcome.DECLINED
    try:
        expired = is_escalation_expired(
            checkpoint.deadline,
            receipt_time=observation.receipt_time,
            evaluation_time=observation.evaluation_time,
        )
    except ValueError:
        return SuspensionOutcome.DECLINED
    if not expired:
        return SuspensionOutcome.PENDING

    target = transition(checkpoint.state, State.SUSPENDED)
    try:
        committed = store.compare_and_set_state(
            run_id=run_id,
            escalation_id=escalation_id,
            revision=checkpoint.revision,
            expected=checkpoint.state,
            target=target,
        )
    except Exception:
        committed = False
    if committed is not True:
        current = _read_checkpoint(store, run_id, escalation_id)
        if current is None or current.state is not State.SUSPENDED:
            return SuspensionOutcome.DECLINED
    return SuspensionOutcome.SUSPENDED
