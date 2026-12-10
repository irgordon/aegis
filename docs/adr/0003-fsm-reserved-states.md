# ADR-0003: FSM reserved states — the seven documented transitions are the complete table

## Status

Accepted (2026-12-08, Ian's ruling)

## Context

Phase 0 found that ORCHESTRATOR_FSM_CONTRACT.md names ten baseline states but documents only seven transitions. APPROVED, FAILED, and CANCELED have no documented transitions into or out of them, and SUSPENDED has no documented exit: the contract's statement that resumption requires a new bound approval is a textual statement, not a defined state transition.

## Decision

- Do not infer or implement any missing transition. The seven documented transitions remain the complete allowed-transition table for v0.1.0.
- APPROVED, FAILED, and CANCELED remain **reserved states** with no legal ingress or egress, unless a move is already covered by one of the seven documented transitions.
- SUSPENDED remains **non-resumable** in the current FSM. SUSPENDED → RUNNING must continue to be rejected.
- A textual statement that resumption requires a new bound approval does not, by itself, define a state transition.
- Every transition absent from the normative table must **fail closed**.

This is appropriate for a contracts-only phase: it preserves the distinction between representing a state and implementing the behavior that reaches or leaves that state.

## Governance disposition for missing transitions

Missing transitions are resolved through **both** of these artifacts:

1. **An ADR** recording the rationale, lifecycle semantics, authority requirements, and compatibility implications.
2. **A contract amendment** adding the resulting transitions to the normative allowed-transition table in ORCHESTRATOR_FSM_CONTRACT.md.

An ADR may explain a decision, but it does not independently override the FSM contract. Code and tests change only after the contract amendment is approved.

## Versioning

- A future change that only **adds** transitions may be released as **v0.1.x**, if those transitions were clearly reserved and introduce no incompatible contract change.
- A change that alters existing state meaning, removes a rejection guarantee, or alters externally observable lifecycle assumptions is **v0.2.0**.

## Consequences

- `aegis.fsm` and its tests stand as built in Phase 0; no code change follows from this ruling.
- Any future proposal to make SUSPENDED resumable, or to give APPROVED, FAILED, or CANCELED legal moves, arrives as an ADR plus a contract amendment, in that order of approval, before any code changes.
