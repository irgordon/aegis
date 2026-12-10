# AEGIS
# Orchestrator FSM Contract v1.1

## Purpose

This document defines the finite state machine contract that AI orchestrators must follow when integrated with AEGIS.

The contract prevents state drift, prompt-injection re-entry, infinite waiting loops, and non-deterministic replay.

## Core Rule

The orchestrator plans.

AEGIS governs.

When AEGIS returns pending, the orchestrator must stop active execution and persist state.

## States

Baseline states:

- CREATED
- RUNNING
- PENDING_HITL
- APPROVED
- DENIED
- EXECUTED
- FAILED
- CANCELED
- BLOCKED
- SUSPENDED

## Transition: Created to Running

A run enters RUNNING when the orchestrator begins execution and submits tool requests through AEGIS.

## Transition: Running to Pending

When AEGIS returns pending, the orchestrator stores last_tool, stores run state, stops active execution, and does not block in memory.

## Transition: Pending to Running

When approval is granted, the orchestrator rehydrates durable state, marks just_resumed_from_hitl, resubmits the stored tool call exactly, and does not call planning before replay.

## Transition: Running to Blocked

When AEGIS returns blocked, the boundary has already persisted the decision record and reports the write in `decision_put`. The orchestrator preserves state, carries the blocked record_id as a checkpoint reference, stops the affected operation, and does not retry automatically. If `decision_put` reports `STORAGE_FAILURE`, the orchestrator treats the stop as an operator stop: it surfaces the failed receipt to the operator, does not treat the run as cleanly blocked with evidence, and does not anchor a checkpoint to a record_id that was never persisted. It does not present a manufactured choice to the human.

## Transition: Pending to Suspended

When a T2 deadline passes without explicit approval, the orchestrator moves to SUSPENDED, preserves state, and applies the stated default action. Suspension is not approval. Resumption requires a new bound approval that references the original escalation.

Retention times and resume checks live in OPERATIONAL_DEFAULTS.md.

## Transition: Running to Denied

When AEGIS returns denied, the orchestrator stops that action path. No execution occurs.

## Transition: Running to Executed

When AEGIS returns success, the orchestrator records result, clears replay metadata if applicable, and resumes normal planning only after successful execution.

## Replay Rule

Replay must not invoke the LLM planning layer.

Replay must use stored tool name, stored parameters, stored execution identity, stored replay token, and pinned policy context.

## Invalid Behavior

Invalid orchestrator behavior includes sleeping while waiting for approval, asking the LLM to regenerate approved action, changing parameters after approval, bypassing AEGIS for direct tool call, treating pending as success, treating a deadline as approval, escalating a T0 failure to a human, manufacturing a decision when no decision exists, and retrying irreversible action without idempotency check. The orchestrator must not retry beyond the recovery budget.

## Required Stored Fields

The orchestrator should persist run_id, task_id, action_id, execution_id, last_tool, last_params, replay_token, attempt_number, state, policy_bundle_id if provided, approval_id where applicable, authority tier, escalation_id where applicable, recovery budget state, default action, and deadline where applicable.

## Response Handling

AEGIS responses map as follows:

- ok: process result and continue
- denied: stop action path
- pending: persist state and stop active execution
- failed: stop or follow documented recovery within budget
- blocked: preserve state, reference the persisted blocked decision record, and stop the affected operation; do not retry. A failed decision write is an operator stop
- suspended: preserve state and apply stated default, await new bound approval

## Final Rule

An orchestrator integrated with AEGIS must be resumable, deterministic, and unable to reinterpret an already approved action.
