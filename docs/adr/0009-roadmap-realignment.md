# ADR-0009: Roadmap adopted; sequence realigned to Repository Mediation

## Status

Accepted (2026-12-08, Ian's direction)

## Context

Ian supplied `ROADMAP.md` — the human-owned release sequence, now installed byte-identical at `docs/ROADMAP.md` — and audited the build against it. The audit found the build aligned through v0.2.0 but divergent from v0.3.0 onward: the roadmap assigns v0.3.0 to Repository Mediation, v0.4.0 to Boundary Enforcement, and v0.5.0 to Evidence Record, while the build — following Ian's phase authorizations in chat, issued before the roadmap was supplied — delivered evidence recording at v0.3.0 and evidence persistence at v0.4.0, with mediation not yet built. Ian directed realignment: Repository Mediation is the next phase, per the roadmap.

## Decision

- The roadmap governs the sequence from here. Released versions are history and are **not** renumbered; the mapping between released versions and roadmap milestones is recorded here instead.
- Version-to-milestone mapping as of this ADR:
  - v0.0.0 Bootstrap — roadmap outcome delivered.
  - v0.1.0 Authority Contract — delivered in part (contract types for API, policy, FSM); a machine-readable task-scope and authorization-source model remains outstanding.
  - v0.2.0 Deterministic Decision Core — roadmap outcome delivered (outcome vocabulary follows the governance docs: allow/deny/pending/blocked).
  - v0.3.0 / v0.4.0 as released — evidence record creation and persistence: the roadmap's v0.5.0 Evidence Record outcome delivered early and in part (decision records; execution results and human approval references deferred per ADR-0006 because mediation and elevation do not exist yet).
  - Next release, v0.5.0 — Repository Mediation: the roadmap's v0.3.0 outcome.
  - Following releases proceed in roadmap order: Boundary Enforcement, then completion of the Evidence Record outcome (execution results, approval references), Human Elevation, Failure Containment, End-to-End Integration, Production Candidate, Production Use.
- The roadmap file itself is unchanged by this ADR. Any change to a roadmap outcome, invariant, or failure model requires Ian's explicit roadmap approval and an ADR, per the roadmap's own change boundary.

## Consequences

- Phase planning now starts from the roadmap milestone, not from the previous phase's neighbor.
- The evidence subsystem is ahead of sequence and will be completed in its roadmap position, after mediation and boundary enforcement exist to produce execution results.
- The outstanding Authority Contract remainder (task scope, authorization sources) must be scheduled explicitly; mediation's design will state what it assumes about task scope and flag the rest as a stop condition rather than inventing it.
