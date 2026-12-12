# ADR-0042: Implement protected dependency changes

Status: Accepted for v1.1.0
Date: 2026-12-11

## Context

The v1.0.4 review confirmed a governance gap: GOVERNANCE Rule 3 and
ARCHITECTURE §3–§4 require explicit authority and deterministic
detection for protected changes (schema changes, dependency
manifests, authorization policy files), but the runtime granted only
`read`/`create`/`modify` per path and never inspected write content.
A general grant to modify a file did not establish that a protected
change within it was authorized. The operator approved the design in
ADR-0041 (protected dependency changes) and approved this
implementation scope, with the file list corrected against the live
tree at `24f2c72`: the mediator lives in `mediator.py`, the policy
bundle and evaluation in `engine.py`, approval binding in
`approval.py`, and decision evidence in `evidence.py`. The design
ADR file itself is not in this tree; it is landed separately.

## Decision

1. Version: 1.1.0, from 1.0.4. Additive optional fields only; no
   breaking change, so no major version; a new enforcement
   capability, so a minor version.
2. A pure detector, `src/aegis/boundary_detector.py`, classifies one
   proposed write against one configured protected action. It
   compares the parsed `[project].dependencies` of the checked bytes
   and the proposed bytes as a set: equal sets are `ordinary`
   (description-only edits, reordering, comments and formatting are
   ordinary); differing sets are `protected`; anything it cannot
   establish — a missing or unreadable checked file, malformed TOML
   on either side, a malformed dependency value, an unsupported
   configured field, or a `dependencies` set declared `dynamic` in
   `[project].dynamic` on either side (an unresolved dynamic set
   cannot be established statically) — is `indeterminate`, with the
   reason recorded on the assessment. It performs no I/O, holds no
   state, and judges nothing about whether a dependency is
   desirable.
3. The policy bundle gains an additive optional field,
   `protected_actions`: a list of configured entries, each a path, a
   field, and a rule identity. Bundles without the field parse as
   before with an empty protected list and unchanged behavior. The
   field is part of the bundle content the policy hash is computed
   over whenever any protected action is configured; a bundle with
   none hashes exactly as before this change (the hash is recomputed
   at load, as before, so no stored artifact changes meaning). For
   this increment the single rule is
   `[project].dependencies` in the configured `pyproject.toml`, and
   the loader enforces that at load time: an entry naming any other
   field is rejected as unsupported, and more than one entry for a
   single path is rejected as ambiguous — a configured rule must
   never disappear from enforcement because of selection order.
4. The decision core applies the protected rule alongside the
   existing tool, tier, and scope requirements, taking the detector's
   assessment as an input fact (the core stays pure and reads no
   filesystem). An `indeterminate` assessment denies, fail closed. A
   `protected` assessment without a bound protected approval is
   PENDING (elevation). An ordinary `ALLOW` cannot override a missing
   protected approval; a protected approval cannot widen path scope
   or override a denial or prohibition — deny and T3 prohibition
   still win, and the tool's own class and tier requirements still
   apply. `TaskScope` is unchanged: it grants ordinary `modify`
   only; protected authority is separate and never widens scope.
   Request parameters cannot grant path permission or protected
   authority.
5. Elevation reuses the existing approval workflow with the binding
   this change requires: the artifact additionally carries the
   protected rule identity, the path, and the SHA-256 digests of the
   checked and proposed bytes. Validation derives the protected
   check from the decision's own assessment (never from a
   caller-supplied expectation) and fails with a dedicated
   `protected_mismatch` status unless the artifact's binding matches
   the assessed change exactly; a generic approval that never
   identified the protected change does not authorize it. The
   escalation presented to the human binds the same assessment: its
   identity covers the rule identity, the path, both digests, and
   the dependency delta (added and removed), so changing the checked
   baseline changes the escalation ID even when the proposed request
   is identical. The approval is human, attributable, and recorded
   in evidence, as existing approvals are. The artifact's protected
   fields are additive and optional: artifacts without them validate
   exactly as before for non-protected flows, and a partial
   protected binding is malformed. The escalation also binds the
   target identity captured at the reviewed inspection (the
   filesystem identity, carried in the escalation's
   identity-covered content, not in the legacy decision record):
   replacing the target with identical bytes after human review
   changes the rebuilt escalation at dispatch, the approval fails
   as an escalation mismatch, and the write stops for a fresh
   check — the identity binding spans the whole approval interval,
   not only the mediator's final guard.
6. The boundary coordinates, in authority order: it first evaluates
   the request on policy alone, and only when that decision survives
   (not denied, not blocked) and the task scope grants the operation
   on the target path does it inspect — obtaining the checked bytes
   and the target's filesystem identity through the mediator (the
   only repository-reading component), running the detector, and
   presenting the assessment to the decision core for the final
   decision. A prohibited or out-of-scope request therefore triggers
   zero inspection and never receives a decision carrying the
   checked file's digest. For a configured target — an existing
   manifest by design — inspection additionally requires the
   existing-target `MODIFY` grant: a create-only grant on that exact
   path does not authorize reading the existing file's content,
   digest, or dependency delta. On an approved elevation it records
   the rule identity and the approval identity with the decision.
7. The mediator owns the inspection-to-mutation guard for **every
   assessed write**, ordinary or protected — an ordinary verdict is
   a snapshot claim like any other, and an unguarded ordinary edit
   could overwrite an intervening protected change. It acquires an
   exclusive repository lock (a sibling lock file beside the
   repository root, the pattern the evidence store uses), then
   revalidates under the lock, in order: re-read the target,
   compare its filesystem identity (device and inode) to the
   identity captured at inspection, compare its digest to the
   assessed checked digest, compare the proposed digest to the
   assessed proposed digest, and re-run the detector to confirm it
   still reports the assessed verdict. Any mismatch — including a
   same-content replacement, which only the identity comparison
   catches — stops the write with the file intact and a fresh check
   required. The lock is held through the mutation. The evidence
   store's lock is a different lock and is never used as a
   substitute. Deployment requirement: the guard's prevention holds
   among writers that honor the repository lock; in the supported
   profile all writes go through the mediator. A writer that
   ignores the lock is still detected at revalidation (identity and
   digest), but prevention between revalidation and mutation is
   guaranteed only for lock-honoring writers.
8. Evidence records the assessment as its own record
   (`protected_assessment`), linked to the decision by the decision
   record ID: protected action (field), path, rule identity,
   verdict, digest of checked bytes, digest of proposed bytes, the
   dependency delta, the indeterminate reason when one applies, and
   the approval identity. It is deliberately not a field inside the
   decision record: operation IDs bind the decision record, an
   assessment snapshots the repository at inspection time, and
   embedding it would make a successful write invalidate its own
   reconciliation handle (the review's second finding). With the
   assessment in a linked record, the decision record stays the pure
   policy decision — stable across the write it authorizes — and
   reconciliation binds against the original operation as before.
   Decision and execution records without a protected assessment are
   unchanged; no existing field changes meaning. The approval record
   likewise carries the protected binding when one was presented.
   Reconciliation of an approval-bound operation — and retry,
   whose binding drift is the same — recovers the original binding
   directly: the dispatch decision was the approval-bound
   allowance, so after the write the boundary re-derives that
   decision (the same evaluation with the approval facts applied)
   and binds the presented ID against its record. Recovery restores
   the binding only; an actual re-execution still re-binds the
   decision the caller presents inside the mediator, so retrying a
   protected change requires re-presenting its approval, exactly as
   dispatch did.
   The cryptographic binding check admits the re-derived candidate
   only if the ID was genuinely issued for that exact decision,
   request, budget, and effective scope — a different operation's
   handle on the same configured path is rejected, as are a
   different request and a different budget — and the recovered
   intent goes to provider lookup, so a proven `COMMITTED` is
   returned when the provider holds one. No shape-based fallback
   remains: an ID that binds against neither the fresh nor the
   re-derived decision raises the binding rejection.
   This lookup also applies when T2 still requires approval after the write.
   A reconstructed binding can only query the provider. A retry can enter
   the claim and mediation path only when its freshly authorized decision
   and effective scope bind the supplied handle directly. A fresh pending
   decision retains its evidence receipt alongside the historical outcome.
   Both policy construction paths validate the protected path and require
   a nonempty rule ID. The bundle snapshots each supplied rule into a
   separate frozen value before validation. Hashing and enforcement use
   that same snapshot. Initialization and trusted restoration reject
   reinitializing an existing rule. At the dictionary boundary omission selects an empty
   list and explicit null raises `ValueError`.
9. Tests are minimal and reuse existing surfaces: detector unit
   tests in `tests/test_boundary_detector.py` (description-only,
   add, remove, replace, reordering, comments/formatting, malformed
   checked, malformed proposed, missing file, empty-to-non-empty,
   non-empty-to-empty, dynamic declarations, the recorded delta) and
   integration tests in `tests/test_protected_dependency_changes.py`
   through the public boundary against a real temporary repository,
   plus mediator-level guard tests for post-approval target change
   and path replacement. The release gate test is migrated in place
   to 1.1.0; its ADR range stays through 0040, because ADR-0041 is
   landed as Proposed pending operator disposition (Finding 4's
   explicit-set assertion remains a separate change).

## Review corrections (2026-12-11)

The operator's review of the first implementation round returned
this ADR to Proposed with five findings; each is corrected above and
proven by tests added in the same files:

1. **Guard every configured write (Blocker).** The guard covered
   only protected verdicts; it now covers every assessed write,
   rechecks target identity (a same-content replacement is detected,
   not just a byte change), both digests, and the expected verdict.
   Tests: a stale ordinary edit leaves intervening bytes intact; a
   same-content replacement stops the write.
2. **Reconciliation handle invalidated by its own write (Blocker).**
   The assessment moved out of the decision record into a linked
   `protected_assessment` record (Decision 8), so the decision
   record an operation ID binds is stable across the write.
   Confirmed by reproduction before the fix (dispatch `COMMITTED`,
   reconcile raised `ValueError`) and after (reconcile answers
   `UNKNOWN`, provider-free). Tests reconcile a successful ordinary
   edit and a successful protected change.
3. **Escalation did not bind the assessment (High).** The
   escalation now carries the rule identity, path, both digests, and
   the dependency delta in its identity-covered content, and
   approval validation derives the protected check from the
   decision. Test: changing the checked baseline changes the
   escalation ID for an identical proposed request.
4. **Inspection preceded ordinary authority (High).** Authorization
   is now two-phase (Decision 6): policy and path authority first,
   inspection only for a surviving, in-scope request. Tests count
   inspection calls for a prohibited tool and for a missing path
   grant: zero in both cases.
5. **Dynamic dependencies classified as ordinary (High).** A
   `dependencies` entry in `[project].dynamic` on either side is
   indeterminate, with the reason recorded (Decision 2). Tests at
   the detector level and through the boundary (denied before
   mutation, reason in the decision and the assessment record).

## Review corrections, second round (2026-12-11)

The operator's second review held re-acceptance with three further
findings and one policy-input issue; ADR-0041's design file also
landed in this round as
`docs/adr/0041-protected-dependency-changes.md`, retaining its
Proposed status for operator disposition (the release gate's ADR
range stays through 0040 while 0041 is Proposed). The retained, untracked ADR-0041 design-worktree copy has
SHA-256 `7b139134958607374c8cc30c0c57af77eb57fe92e3c82a5e99f663a6aa2f085a`.
The file at landing commit `c31c0c3` and at tag `v1.1.3` has
SHA-256 `a477e485390279bd55c8b3082317b1e2235c346ad2764d7bb639c7eebe4284fc`.
The two copies differ only on line 61: the design-worktree copy
says “the missing governance document”; the landed copy says
“policy files.” The original scope ruling explicitly deferred
adding `docs/governance/BOUNDARY_GOVERNANCE.md`. No independent
receipt was found identifying the exact bytes supplied for
landing. The author, timing, and authorization of the
substitution remain unverified.

(2026-12-12) Operator decision: the operator selected “the
missing governance document” to align line 61 with the recorded
scope ruling. ADR-0041 line 61 is corrected to that wording in
this change; ADR-0041's Proposed status and its five acceptance
criteria are unchanged.

1. **Reconciliation could not distinguish the original operation
   (Blocker).** The shape-based `UNKNOWN` fallback is removed.
   Reconciliation now recovers the original bound intent by
   re-deriving the approval-bound decision and binding against its
   record (Decision 8); the recovered intent reaches provider
   lookup. Tests: a provider-backed reconcile after a protected
   write returns the proven `COMMITTED` with the execution's hash
   and size, and a well-formed handle belonging to a different
   operation on the same configured path is rejected with the
   binding error.
2. **Target identity did not span the approval interval
   (Blocker).** The escalation now binds the target identity
   captured at the reviewed inspection (Decision 5). Test, through
   the public boundary: replacing the target with identical bytes
   after approval fails approval validation as an escalation
   mismatch, preserves the replacement, and executes nothing.
3. **Create-only authority admitted to inspection (High).**
   Inspection of a configured target now requires the
   existing-target `MODIFY` grant (Decision 6). Test: a caller with
   the exact path but only `CREATE` triggers zero inspection calls,
   distinct from the no-grant case.
4. **Loader admitted ambiguous configuration (policy input).**
   Unsupported fields and multiple rules for one path are rejected
   at load (Decision 3). Tests cover both rejections.

## Acceptance gate (enforceable)

The five acceptance cases in ADR-0041 §5 did not name a
reconcile-after-write trace against a configured manifest; the
first implementation verified against the cases as written and the
gap surfaced only in review. That is a defect in the acceptance
specification as much as in the implementation discipline, and this
section closes it in the ADR rather than relying on habit. For
this ADR, and as the standing rule for stateful changes, a report
of done is incomplete without all three artifacts:

1. **Lifecycle trace.** Dispatch → reconcile → retry against a
   configured manifest, with exact inputs and expected outcomes at
   each step, and the trace output — including record IDs and
   digests — preserved as evidence:
   `docs/verification/runs/2026-12-12-adr0042-lifecycle-trace.txt`.
   The trace's six steps: (1) protected dispatch without approval →
   `PENDING`, no execution, file intact, assessment record carries
   verdict, rule, and both digests; (2) approved dispatch of the
   exact change → `COMMITTED`, approval and execution records
   persisted; (3) reconcile of the original handle with the
   provider holding the proof → proven `COMMITTED` with the
   execution's hash and size, provider queried with the original
   ID, mediator not invoked; (4) retry of the committed operation →
   recovered `COMMITTED`, mediator not invoked; (5) reconcile with
   a different operation's handle on the same configured path →
   binding rejection; (6) ordinary edit → `COMMITTED`, then
   reconcile with no proof available → `UNKNOWN`, file intact. On
   this path `UNKNOWN` is never a local fallback: it is the
   provider's answer, and the trace shows the recorded basis for
   the write (decision, assessment with both digests, execution
   record) alongside it.
2. **Invariants before edit.** The invariants the change touches,
   the existing tests that cover them, run and reported before the
   edit:
   `docs/verification/runs/2026-12-12-adr0042-invariants-before.txt`
   (operation-binding integrity; intent-to-decision linkage;
   non-ALLOW decision persistence; checked-action-is-executed-action;
   frozen interfaces and the TCB; unconfigured-bundle hash
   stability; escalation identity binding — 30 tests, passing
   before the acceptance-package edits).
3. **Fail-without-fix.** For each correction, the named test that
   proves it, shown failing with the fix removed in a scratch copy
   and passing with it restored:
   `docs/verification/runs/2026-12-12-adr0042-fail-without-fix.txt`.
   Reconcile recovery → `test_reconcile_after_protected_change_returns_proven_commit`;
   escalation identity binding →
   `test_same_content_replacement_after_approval_stops_dispatch`;
   guard on every assessed write →
   `test_mediator_guard_stops_a_stale_ordinary_edit`; authority
   before inspection →
   `test_missing_path_authority_triggers_zero_inspection_calls` and
   `test_create_only_grant_on_configured_path_triggers_zero_inspection`.
   A green suite count alone is not evidence for any of these.

## Acceptance record

The public boundary returned the same protected `PENDING` decision before
and after mutation of the caller's retained rule. The manifest stayed intact,
and reconstruction from the bundle's owned rules reproduced its original
policy hash. The pinned local acceptance run passed all 367 tests and all
six lifecycle steps. The CI gate passed on implementation commit
`c31c0c3`. [CI run 48924172437](https://github.com/irgordon/aegis/actions/runs/48924172437)

## Consequences

- An unauthorized dependency change to an otherwise writable
  `pyproject.toml` now stops for elevation bound to the exact
  change; an ordinary edit to the same file proceeds under the
  ordinary grant. This closes the v1.0.4 review's High finding for
  the dependency rule only; the broader roadmap gate for other
  protected changes (schema, public interface, policy files) remains
  open.
- An assessed write whose target changes between inspection and
  mediation cannot execute: the mediator's guard revalidates
  identity, digests, and verdict under lock and stops with the file
  intact — for ordinary edits as well as approved protected changes.
- Fail closed throughout: indeterminate inspection denies at the
  decision core, and indeterminate revalidation stops at the
  mediator.
- As in ADR-0035 through ADR-0040, the version move lands with
  implementation because the gate test asserts it; this ADR stays
  Proposed until the post-approval gate run at 1.1.0 passes, and
  only then is marked Accepted, with the changelog suite bullet
  updated to the post-approval wording.

## Alternatives considered

- A protected permission tier inside `TaskScope`: rejected in the
  approved design — it cannot catch a protected change inside an
  otherwise ordinary writable file, which is the review's probe
  case, and protected authority must not widen scope.
- Content inspection inside the mediator alone, without a policy
  rule: rejected, because authorization is the decision core's
  function; the mediator enforces a decision, it does not make one.
- Declaring the gap a documented limitation of the profile:
  rejected by the operator's ruling — the governance contract
  requires enforcement, and this increment implements the first
  rule.
