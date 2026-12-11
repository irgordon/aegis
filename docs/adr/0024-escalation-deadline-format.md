# ADR-0024: Validate UTC deadlines when assembling escalations

## Status

Accepted for v0.14.0 after the verified post-sync full suite passed all 281 tests. [Release verification](../../CHANGELOG.md#0140---2026-12-09)

## Context

ADR-0013 requires every escalation to carry an explicit UTC deadline and default action. Assembly previously accepted any nonempty string, including values with no interpretable instant. The exact deadline text participates in the escalation ID used by approvals. [Escalation contract](0013-human-elevation.md)

## Decision

`build_escalation()` requires a string containing a valid calendar date and time in the form `YYYY-MM-DDTHH:MM:SS`, optionally followed by a decimal point and one to six fractional digits. All digits are ASCII. The suffix must be uppercase `Z` or exactly `+00:00`. An omitted deadline or an invalid value raises `ValueError` naming `deadline`.

Validation leaves the supplied spelling in both the escalation and its hash input. For example, equivalent instants ending in `Z` and `+00:00` continue to have distinct IDs when all other fields are identical. A historical deadline is valid. Assembly reads no clock.

## Consequences

Callers supplying free text, a non-UTC offset, or a timestamp outside this grammar must provide a valid UTC deadline. Existing valid spellings retain their escalation IDs. Applying the default action when time expires remains a separate decision for the orchestrator. Neither approval issuance time nor evaluation time establishes when approval was received. [Orchestrator contract](../ORCHESTRATOR_FSM_CONTRACT.md#transition-pending-to-suspended)
