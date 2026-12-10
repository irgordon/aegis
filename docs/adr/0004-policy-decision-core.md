# ADR-0004: Policy decision core semantics

## Status

Accepted (2026-12-08, under Ian's Phase 1 authorization). The second doc-driven extension below (unknown-tool decisions reporting L3/T3) is **superseded by ADR-0005** (2026-12-08 ruling): unknown-tool decisions are UNCLASSIFIED/UNASSIGNED. The `DecisionOutcome.BLOCKED` extension was approved as recorded.

## Context

Phase 1 implements policy evaluation against the Phase 0 contracts. POLICY_ENGINE.md defines the rules but not an evaluation order, and two of its requirements reach beyond the Phase 0 type definitions. Both are resolved here from the normative text, not by invention, and are flagged for Ian's review.

## Decision

`aegis.engine.evaluate()` is a pure, deterministic function over typed inputs (request, policy bundle, budget state, budget-exhausted flag, approval fact). Evaluation order:

1. **Unknown tool** → DENY (POLICY_ENGINE: unknown tools deny by default).
2. **Missing classification** (a rule lacking capability class or authority tier) → DENY.
3. **Tier T3** → DENY, even when an approval fact is presented.
4. **Budget exhausted** → BLOCKED when no T2 decision exists; PENDING when a T2 decision exists.
5. **Approval fact presented** → ALLOW (T3 already denied above).
6. **Class rules** → L0/L1 allow at T0/T1; L2 allows only via the policy-defined safer path (tier T1 with a recorded rationale in the rule); L3 approvable and all remaining T2 cases → PENDING.

Two doc-driven extensions to the Phase 0 types:

- **`DecisionOutcome.BLOCKED` added.** POLICY_ENGINE's Recovery Budgets section states the engine returns BLOCKED on budget exhaustion; the Phase 0 enum had only allow/deny/pending. The addition is additive — no existing outcome changed meaning — and is taken directly from the normative text.
- **Unknown-tool decisions report L3/T3.** The decision record requires a capability class and an authority tier, and an unknown tool has neither. The record reports the most restrictive values, with the reason stating the tool is unknown and denied by default, so the record never claims a classification the policy did not make.

Approval is an **input fact** supplied by the caller; the engine never seeks, grants, or records it. There is **no deadline input**: time passing cannot change a decision (INV-020). Recording of T0/T1 decisions and assembly of the nine-field T2 escalation object belong to the evidence and API phases respectively; the engine's side-effect-free rule (POLICY_ENGINE) puts both outside this module.

## Consequences

- Decision behavior is externally observable and fully explained by each decision's reason, applicable rule, and provenance — hence the v0.2.0 release target.
- If Ian rules differently on either doc-driven extension, the change is small and localized: the outcome enum and the unknown-tool branch.
- The POLICY_ENGINE testing requirements not owned by the decision core (T1 decision recorded; T2 escalation contains all nine contract fields) remain open for the phases that own recording and escalation assembly, and are tracked in the Phase 1 verification record.
