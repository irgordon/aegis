"""Orchestrator finite state machine (docs/ORCHESTRATOR_FSM_CONTRACT.md).

The transition table contains exactly the transitions the contract
documents, one section per transition. Per ADR-0003, states the contract
names but gives no transition for (APPROVED, FAILED, CANCELED) are reserved
states with no legal ingress or egress, and SUSPENDED is non-resumable:
every transition absent from this table fails closed. Missing transitions
are resolved only by an ADR plus an approved contract amendment, in that
order, before any code change.
"""

from enum import Enum


class State(Enum):
    """The contract's ten baseline states."""

    CREATED = "CREATED"
    RUNNING = "RUNNING"
    PENDING_HITL = "PENDING_HITL"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"
    BLOCKED = "BLOCKED"
    SUSPENDED = "SUSPENDED"


TRANSITIONS: dict[State, frozenset[State]] = {
    State.CREATED: frozenset({State.RUNNING}),
    State.RUNNING: frozenset({State.PENDING_HITL, State.BLOCKED, State.DENIED, State.EXECUTED}),
    State.PENDING_HITL: frozenset({State.RUNNING, State.SUSPENDED}),
    State.APPROVED: frozenset(),
    State.DENIED: frozenset(),
    State.EXECUTED: frozenset(),
    State.FAILED: frozenset(),
    State.CANCELED: frozenset(),
    State.BLOCKED: frozenset(),
    State.SUSPENDED: frozenset(),
}


def can_transition(current: State, target: State) -> bool:
    """True only when the contract documents this exact transition."""
    return target in TRANSITIONS[current]


def transition(current: State, target: State) -> State:
    """Move to target, or raise ValueError when the move is not documented.

    Callers treat an undocumented move as an invariant violation of the
    unit of work, never as a state to guess around.
    """
    if not can_transition(current, target):
        raise ValueError(f"undocumented transition: {current.value} -> {target.value}")
    return target
