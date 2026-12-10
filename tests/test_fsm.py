import pytest

from aegis.fsm import State, can_transition, transition

DOCUMENTED = [
    (State.CREATED, State.RUNNING),
    (State.RUNNING, State.PENDING_HITL),
    (State.PENDING_HITL, State.RUNNING),
    (State.RUNNING, State.BLOCKED),
    (State.PENDING_HITL, State.SUSPENDED),
    (State.RUNNING, State.DENIED),
    (State.RUNNING, State.EXECUTED),
]

UNDOCUMENTED = [
    (State.CREATED, State.EXECUTED),
    (State.CREATED, State.PENDING_HITL),
    (State.EXECUTED, State.RUNNING),
    (State.DENIED, State.RUNNING),
    (State.BLOCKED, State.RUNNING),
    (State.SUSPENDED, State.RUNNING),
    (State.PENDING_HITL, State.EXECUTED),
    (State.RUNNING, State.APPROVED),
    (State.RUNNING, State.FAILED),
    (State.RUNNING, State.CANCELED),
    (State.RUNNING, State.RUNNING),
]


@pytest.mark.parametrize(("current", "target"), DOCUMENTED)
def test_documented_transitions_are_allowed(current: State, target: State) -> None:
    assert can_transition(current, target)
    assert transition(current, target) is target


@pytest.mark.parametrize(("current", "target"), UNDOCUMENTED)
def test_undocumented_transitions_are_rejected(current: State, target: State) -> None:
    assert not can_transition(current, target)
    with pytest.raises(ValueError):
        transition(current, target)


def test_all_ten_baseline_states_exist() -> None:
    assert len(State) == 10
