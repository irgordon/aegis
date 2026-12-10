# ADR-0018: Require finite recovery cost and time limits

## Status

Accepted.

## Context

A recovery budget bounds the cost and duration of recovery. The previous range checks admitted NaN and positive infinity. No production caller uses infinity as an unlimited budget. The policy loader also checked types before constructing the budget, causing its exception behavior to differ from direct construction. [Recovery budgets](../POLICY_ENGINE.md#recovery-budgets)

## Decision

`RecoveryBudget` validates `max_cumulative_cost` and `max_elapsed_seconds` independently at construction. Each accepts an integer or float representable as a finite nonnegative float. Both signs of zero are valid. Negative finite values, NaN, and either infinity raise `ValueError`. Nonnumeric values and booleans raise `TypeError`.

`PolicyBundle.from_dict()` requires both fields and passes their values directly to the constructor. `dataclasses.replace()` and `copy.replace()` reconstruct through that same initializer. Trusted pickle restoration validates the saved fields through the constructor before restoring state.

## Consequences

For a supplied nonnumeric limit, `PolicyBundle.from_dict()` now raises `TypeError` where it previously raised `ValueError`. Callers loading policy data should handle both exceptions. Previously stored budgets with an invalid limit fail validation on trusted restoration.
