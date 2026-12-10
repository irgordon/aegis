# ADR-0005: Unknown-tool decisions are UNCLASSIFIED / UNASSIGNED

## Status

Accepted (2026-12-08, Ian's Phase 1 ruling). Supersedes the second doc-driven extension of ADR-0004 (unknown-tool decisions reporting L3/T3). ADR-0004's approval of `DecisionOutcome.BLOCKED` stands unchanged.

## Context

Phase 1 reported unknown-tool decisions with capability class L3 and authority tier T3, because the decision record requires both fields and an unknown tool has neither. Ian's ruling: the fail-closed behavior is correct (unknown tool → DENY, no approval override, reason identifies the tool as unknown), but recording L3/T3 is not acceptable. Those values have defined policy meanings, and a reason field cannot undo the structured claim that the decision was classified L3/T3. An unknown tool is **unclassified**, not classified at the most restrictive known values.

## Decision

The decision-record contract is amended (POLICY_ENGINE.md, Outputs, amendment of 2026-12-08) so classification fields can explicitly represent the absence of a policy classification, using typed sentinel values rather than `None`:

- `CapabilityClass.UNCLASSIFIED`
- `AuthorityTier.UNASSIGNED`

The sentinels:

- are valid only for decisions produced before successful policy classification;
- never participate in class or tier ordering;
- never match a policy rule — policy data naming a sentinel as a rule's classification is rejected at bundle parse;
- are never treated as equivalent to L3 or T3;
- produce a fail-closed decision — a decision carrying either sentinel is always a denial, enforced at `PolicyDecision` construction;
- are rejected wherever a successfully classified decision is required.

The same representation applies per-field to a rule with an incomplete classification: a missing class is reported as UNCLASSIFIED, a missing tier as UNASSIGNED, rather than falling back to L3/T3.

## Consequences

- Released as **v0.2.1**: the intended denial behavior does not change, but the decision record becomes semantically accurate.
- The engine's unknown-tool and missing-classification branches report the sentinels; all classified paths are unchanged.
- Tests prove the sentinels cannot enter ordinary rule evaluation (bundle parse rejects them) or ordering (they are not members of the classified class/tier scales used by the decision table).
