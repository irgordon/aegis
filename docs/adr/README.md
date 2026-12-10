# Architecture Decision Records

Durable decisions about AEGIS are recorded here, one file per decision.

- File name: `NNNN-short-title.md`, numbered sequentially from `0001`.
- Each ADR starts from [0000-template.md](0000-template.md).
- Status is one of: Proposed, Accepted, Rejected, Superseded.
- An accepted ADR is not edited to change its decision; a changed decision gets a new ADR that supersedes the old one, and the old ADR's status is updated to name its successor.

## Index

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-toolchain-pins.md) | Toolchain pins — Python 3.15.3, Bash 5.3.20 | Accepted |
| [0002](0002-python-stdlib-only.md) | Python reference implementation, standard library only at runtime | Accepted |
| [0003](0003-fsm-reserved-states.md) | FSM reserved states — the seven documented transitions are the complete table | Accepted |
| [0004](0004-policy-decision-core.md) | Policy decision core semantics | Accepted (unknown-tool extension superseded by ADR-0005) |
| [0005](0005-unclassified-sentinels.md) | Unknown-tool decisions are UNCLASSIFIED / UNASSIGNED | Accepted |
| [0006](0006-evidence-record-contract.md) | Evidence record contract — fields, canonicalization, identifiers | Accepted |
| [0007](0007-evidence-persistence.md) | Evidence persistence — filesystem backend contract | Accepted |
| [0008](0008-comments-leave-source.md) | Comments leave executable source | Accepted |
| [0009](0009-roadmap-realignment.md) | Roadmap adopted; sequence realigned to Repository Mediation | Accepted |
| [0010](0010-request-binding-and-task-scope.md) | Exact request binding and machine-readable task scope | Accepted |
| [0011](0011-execution-boundary.md) | The execution boundary — one public path to the repository | Accepted |
| [0012](0012-execution-evidence.md) | Execution evidence — a second record family, bound to the first | Accepted |
| [0013](0013-human-elevation.md) | Human elevation — escalation assembly, the approval artifact, and validation | Accepted |
| [0014](0014-approval-execution-binding.md) | Bind approval, repository I/O, and evidence to one decision | Accepted |
| [0015](0015-failure-containment.md) | Require evidence before repository execution | Accepted |
