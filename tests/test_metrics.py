from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from aegis.metrics import (
    HumanAttentionMetrics,
    Measure,
    RecoveryEfficiency,
    SampleMinimums,
    derive_human_attention_metrics,
)

END = datetime(2026, 12, 1, tzinfo=UTC)
START = END - timedelta(days=30)


def observation(kind: str, index: int, **facts: object) -> dict[str, object]:
    return {"kind": kind, "unit_id": str(index), "occurred_at": START, **facts}


@pytest.fixture
def population() -> list[dict[str, object]]:
    rows = []
    for i in range(20):
        rows.extend(
            (
                observation("failure", i, resolved=i < 15, human_intervention=i < 5),
                observation(
                    "escalation",
                    i,
                    approved=True,
                    human_authority_required=True,
                    outcome_changed=i < 10,
                ),
                observation(
                    "restored_recovery",
                    i,
                    cost=2 if i < 19 else 102,
                    elapsed_seconds=60 if i < 19 else 660,
                ),
            )
        )
    rows.extend(observation("run", i, maintenance_minutes=0 if i < 5 else 6) for i in range(10))
    rows.extend(observation("autonomous_action", i, within_assigned_tier=i < 3) for i in range(4))
    return rows


def test_sufficient_population_counts_each_unit_once(population: list[dict[str, object]]) -> None:
    partial = population[0]
    intervention = partial.pop("human_intervention")
    population.extend(
        (
            observation("failure", 0, human_intervention=intervention),
            observation("run", 0, maintenance_minutes=0),
            observation("autonomous_action", 4, occurred_at=END, within_assigned_tier=False),
        )
    )
    result = derive_human_attention_metrics(END, reversed(population))
    assert result == HumanAttentionMetrics(
        Measure(20, 0.5),
        Measure(20, 0.5),
        Measure(10, 3.0),
        Measure(20, RecoveryEfficiency(median_cost=2, median_elapsed_seconds=60)),
        Measure(4, 0.75),
    )
    assert all(measure.sufficient for measure in vars(result).values())


def test_small_sample_affects_only_its_measure(population: list[dict[str, object]]) -> None:
    baseline = derive_human_attention_metrics(END, population)
    rows = [r for r in population if (r["kind"], r["unit_id"]) != ("failure", "19")]
    result = derive_human_attention_metrics(END, rows)
    assert result == replace(baseline, autonomous_recovery_rate=Measure(19, None))
    assert not result.autonomous_recovery_rate.sufficient
    stricter = derive_human_attention_metrics(END, population, minimums=SampleMinimums(failures=21))
    assert stricter == replace(baseline, autonomous_recovery_rate=Measure(20, None))


def test_empty_window_has_no_values(population: list[dict[str, object]]) -> None:
    result = derive_human_attention_metrics(END + timedelta(days=31), population)
    for measure in vars(result).values():
        assert measure.sample_count == 0 and not measure.sufficient and measure.value is None


def test_approval_alone_does_not_count_as_precision() -> None:
    rows = [
        observation(
            "escalation",
            i,
            approved=True,
            human_authority_required=i % 2 == 0,
            outcome_changed=i % 4 < 2,
        )
        for i in range(20)
    ]
    assert derive_human_attention_metrics(END, rows).escalation_precision == Measure(20, 0.25)


def test_missing_time_affects_only_overhead(population: list[dict[str, object]]) -> None:
    baseline = derive_human_attention_metrics(END, population)
    next(row for row in population if row["kind"] == "run").pop("maintenance_minutes")
    result = derive_human_attention_metrics(END, population)
    assert result == replace(baseline, intervention_overhead=Measure(10, None))
    assert not result.intervention_overhead.sufficient


def test_missing_resource_affects_only_efficiency(population: list[dict[str, object]]) -> None:
    baseline = derive_human_attention_metrics(END, population)
    next(row for row in population if row["kind"] == "restored_recovery").pop("cost")
    result = derive_human_attention_metrics(END, population)
    assert result == replace(baseline, recovery_efficiency=Measure(20, None))
    assert not result.recovery_efficiency.sufficient


def test_malformed_evidence_names_the_field() -> None:
    complete = observation("restored_recovery", 1, cost=1, elapsed_seconds=1)
    for field in ("kind", "unit_id", "occurred_at"):
        with pytest.raises(ValueError, match=field):
            derive_human_attention_metrics(END, [{k: v for k, v in complete.items() if k != field}])
    for field, value in (("cost", float("nan")), ("elapsed_seconds", -1), ("cost", "unknown")):
        with pytest.raises(ValueError, match=field):
            derive_human_attention_metrics(END, [dict(complete, **{field: value})])
    with pytest.raises(ValueError, match="within_assigned_tier"):
        derive_human_attention_metrics(
            END, [observation("autonomous_action", 0, within_assigned_tier=1)]
        )
    with pytest.raises(ValueError, match="cost"):
        derive_human_attention_metrics(END, [complete, dict(complete, cost=2)])
    with pytest.raises(ValueError, match="failures"):
        SampleMinimums(failures=19)
