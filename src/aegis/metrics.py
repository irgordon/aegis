"""Human-attention measures from caller-supplied audit observations (ADR-0027)."""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import mean


@dataclass(frozen=True)
class SampleMinimums:
    failures: int = 20
    escalations: int = 20
    runs: int = 10
    recoveries: int = 20

    def __post_init__(self) -> None:
        for field, floor in (
            ("failures", 20),
            ("escalations", 20),
            ("runs", 10),
            ("recoveries", 20),
        ):
            value = getattr(self, field)
            if type(value) is not int or value < floor:
                raise ValueError(f"{field} minimum must be an integer of at least {floor}")


@dataclass(frozen=True)
class Measure[T]:
    sample_count: int
    value: T | None

    @property
    def sufficient(self) -> bool:
        return self.value is not None


@dataclass(frozen=True)
class RecoveryEfficiency:
    median_cost: float
    median_elapsed_seconds: float


@dataclass(frozen=True)
class HumanAttentionMetrics:
    autonomous_recovery_rate: Measure[float]
    escalation_precision: Measure[float]
    intervention_overhead: Measure[float]
    recovery_efficiency: Measure[RecoveryEfficiency]
    authority_compliance: Measure[float]


_FIELDS = {
    "failure": ("resolved", "human_intervention"),
    "escalation": ("human_authority_required", "outcome_changed"),
    "run": ("maintenance_minutes",),
    "restored_recovery": ("cost", "elapsed_seconds"),
    "autonomous_action": ("within_assigned_tier",),
}
_QUANTITIES = {"maintenance_minutes", "cost", "elapsed_seconds"}
type _Measurements = dict[str, float | bool]


def _utc(value: object, field: str) -> datetime:
    if isinstance(value, datetime):
        try:
            if value.utcoffset() == timedelta(0):
                return value.astimezone(UTC)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"{field} must be an aware UTC datetime") from exc
    raise ValueError(f"{field} must be an aware UTC datetime")


def _measurement(field: str, value: object) -> float | bool:
    if field in _QUANTITIES:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError(f"{field} must be a finite nonnegative number")
        try:
            number = float(value)
        except OverflowError as exc:
            raise ValueError(f"{field} must be a finite nonnegative number") from exc
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"{field} must be a finite nonnegative number")
        return number
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean")
    return value


def _median(values: Iterable[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return mean(ordered[(len(ordered) - 1) // 2 : middle + 1])


def derive_human_attention_metrics(
    window_end: datetime,
    observations: Iterable[Mapping[str, object]],
    *,
    minimums: SampleMinimums = SampleMinimums(),
) -> HumanAttentionMetrics:
    if not isinstance(minimums, SampleMinimums):
        raise ValueError("minimums must be SampleMinimums")
    if not isinstance(observations, Iterable):
        raise ValueError("observations must be an iterable of audit observations")
    end = _utc(window_end, "window_end")
    try:
        start = end - timedelta(days=30)
    except OverflowError as exc:
        raise ValueError("window_end must allow a preceding 30-day window") from exc
    units: dict[tuple[str, str], tuple[datetime, _Measurements]] = {}
    for row in observations:
        if not isinstance(row, Mapping):
            raise ValueError("observation must be a mapping")
        kind = row.get("kind")
        if not isinstance(kind, str) or kind not in _FIELDS:
            raise ValueError("kind must identify a supported sample population")
        unit_id = row.get("unit_id")
        if not isinstance(unit_id, str) or not unit_id:
            raise ValueError("unit_id must be a nonempty string")
        occurred = _utc(row.get("occurred_at"), "occurred_at")
        previous_time, measurements = units.setdefault((kind, unit_id), (occurred, {}))
        if occurred != previous_time:
            raise ValueError(f"conflicting occurred_at for {kind} {unit_id!r}")
        for field in _FIELDS[kind]:
            raw = row.get(field)
            if raw is None:
                continue
            value = _measurement(field, raw)
            if field in measurements and measurements[field] != value:
                raise ValueError(f"conflicting {field} for {kind} {unit_id!r}")
            measurements[field] = value

    groups: dict[str, list[_Measurements]] = {kind: [] for kind in _FIELDS}
    for (kind, _), (occurred, measurements) in units.items():
        if start <= occurred < end:
            groups[kind].append(measurements)

    def ready(kind: str, minimum: int) -> bool:
        rows = groups[kind]
        return len(rows) >= minimum and all(len(row) == len(_FIELDS[kind]) for row in rows)

    failures = groups["failure"]
    escalations = groups["escalation"]
    runs = groups["run"]
    recoveries = groups["restored_recovery"]
    actions = groups["autonomous_action"]
    return HumanAttentionMetrics(
        autonomous_recovery_rate=Measure(
            len(failures),
            sum(r["resolved"] is True and r["human_intervention"] is False for r in failures)
            / len(failures)
            if ready("failure", minimums.failures)
            else None,
        ),
        escalation_precision=Measure(
            len(escalations),
            sum(
                r["human_authority_required"] is True and r["outcome_changed"] is True
                for r in escalations
            )
            / len(escalations)
            if ready("escalation", minimums.escalations)
            else None,
        ),
        intervention_overhead=Measure(
            len(runs),
            mean(r["maintenance_minutes"] for r in runs) if ready("run", minimums.runs) else None,
        ),
        recovery_efficiency=Measure(
            len(recoveries),
            RecoveryEfficiency(
                _median(r["cost"] for r in recoveries),
                _median(r["elapsed_seconds"] for r in recoveries),
            )
            if ready("restored_recovery", minimums.recoveries)
            else None,
        ),
        authority_compliance=Measure(
            len(actions),
            sum(r["within_assigned_tier"] is True for r in actions) / len(actions)
            if ready("autonomous_action", 1)
            else None,
        ),
    )
