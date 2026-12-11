# ADR-0027: Derive human-attention measures from audit observations

## Status

Accepted for v0.17.0 after the verified post-sync full suite passed all 301 tests. [Release verification](../../CHANGELOG.md#0170---2026-12-09)

## Context

Governance defines five measures of human attention. Operational defaults set their reporting window and sample minimums. Individual approval and decision records alone cannot establish human maintenance time, actual resource use, or whether human intervention changed an outcome. The caller supplies these facts from audit evidence. [Governance](../GOVERNANCE.md#human-attention-is-a-managed-resource) · [Metric windows](../OPERATIONAL_DEFAULTS.md#metric-windows)

## Decision

`derive_human_attention_metrics(window_end, observations)` uses the preceding 30 days, including the start and excluding the end. The caller supplies aware UTC datetimes. Each observation is a mapping with a `kind`, a nonempty string `unit_id`, and an `occurred_at` timestamp. This timestamp places the underlying unit in the window. Use the same unit time when several audit records describe it. These mappings are reporting inputs; there is no new persisted audit schema.

The caller supplies the complete eligible populations, including unresolved failures, runs with zero maintenance time, and every autonomous action. The caller classifies restored recoveries and autonomous actions before supplying them. For each kind, the derivation counts a unit ID once. Repeated observations may supply different measurements for that unit. Known values must agree; conflicting timestamps or measurements raise a field-named `ValueError`.

| Kind | Measurements | Result and minimum |
| --- | --- | --- |
| `failure` | `resolved`, `human_intervention` | Share of all failures that were resolved without intervention. Minimum 20 failures. |
| `escalation` | `human_authority_required`, `outcome_changed` | Share of all escalations for which both facts are true. Minimum 20 escalations. Approval alone supplies neither fact. |
| `run` | `maintenance_minutes` | Mean human maintenance minutes across distinct runs. Supply the per-run total, excluding time spent directing outcomes. Minimum 10 runs. |
| `restored_recovery` | `cost`, `elapsed_seconds` | Separate medians of recovery cost and elapsed seconds, over the same population. Use one consistent cost unit. Minimum 20 recoveries with both observations. |
| `autonomous_action` | `within_assigned_tier` | Share of executed autonomous actions within tier. Requires all eligible actions and at least one action. A policy allow alone cannot establish the observed result. |

Each measure returns its eligible `sample_count`, a `sufficient` flag, and its value when sufficient. Counts include units with missing measurements. A missing or null measurement after merging, or a count below the minimum, yields `sufficient=False` and `value=None` for that measure alone. A measured zero is valid. An empty window gives five counts of zero and five insufficient results. Callers may raise the four numerical minimums using `SampleMinimums`.

Missing or invalid structural fields and invalid supplied measurements raise `ValueError` naming the field. Flags must be booleans. Cost and time must be finite nonnegative numbers. The caller is responsible for the accuracy and completeness of its evidence.

## Consequences

The derivation reads no clock, collects and persists no evidence, and does not influence authorization or escalation. An insufficient measure remains visible to reporting callers without implying a zero rate or cost.
