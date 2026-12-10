# ADR-0034: Profile closure and Production Candidate gate

Status: Accepted
Date: 2026-12-10

## Context

ADR-0032 declared the supported deployment profile and judged policy
signing a documented limitation of it. ADR-0033 enforced the profile's
single-writer term with the filesystem exclusive claim and recorded the
remaining deferred items — checkpoint backend, crash reconciliation,
and rollback execution — as documented limitations with an operator
procedure. With those two ADRs accepted, the profile work that the
roadmap's Production Candidate stage depends on is complete, but
nothing yet says so in one place, and nothing defines what Production
Candidate must satisfy before it can be declared. This ADR closes the
profile and defines that gate. It builds nothing and starts nothing.

## Decision

1. Profile closure. ADR-0032 plus ADR-0033 constitute the complete
   supported deployment profile for v0.21.0: the declared platform,
   operator model, frozen interfaces, backup and recovery
   expectations, the signing judgment, the enforced exclusive claim,
   and the three documented limitations. No further profile changes
   without a new ADR.
2. Deferred items closure. All deferred items from the profile are
   judged. The exclusive claim is built (ADR-0033). Signing, checkpoint
   backend, crash reconciliation, and rollback execution are documented
   limitations of the profile (ADR-0032, ADR-0033). No unjudged
   deferred items remain from the profile.
3. Production Candidate gate. Production Candidate can be declared
   only when all of the following hold:
   - the full test suite passes;
   - version sync is verified across the distribution version, the
     package version, the README, and the changelog heading;
   - no ADRs are open (every numbered ADR is Accepted);
   - the exclusive claim is enforced (ADR-0033);
   - the profile limitations are documented (ADR-0032, ADR-0033);
   - the backup procedure is documented (ADR-0032);
   - the frozen interfaces are unchanged;
   - the toolchain pins are unchanged and the pin check passes.
4. This ADR does not authorize Production Candidate. It only defines
   the gate. Production Candidate work starts only after a separate
   scope approval, and declaring Production Candidate requires its own
   decision against these criteria.
5. Documentation. The wiki and the changelog record this closure and
   state explicitly that the profile is closed and that Production
   Candidate is gated, not started.

## Consequences

- The profile is a closed basis for judgment: any later proposal is
  either inside the profile, a documented limitation of it, or a new
  ADR changing the profile.
- One test, `tests/test_profile_closure.py`, locks the closure
  documentation against silent drift: it asserts the wiki carries the
  exclusive claim with its failure mode, the three limitations, and
  the closure statement, and that ADR-0033 carries the crash
  reconciliation operator procedure in its own terms. All behavior
  behind those statements is covered by the ADR-0032 and ADR-0033
  tests; this ADR adds no behavior.
- At the time of this ADR the gate criteria hold: the full suite
  passes (319 at v0.21.0), version sync is verified, no ADRs are open,
  the exclusive claim is enforced, the limitations and the backup
  procedure are documented, the frozen interfaces are unchanged, and
  the toolchain pins are unchanged. That the criteria hold does not
  declare Production Candidate; it means the gate can be evaluated
  when Production Candidate is separately scoped and proposed.
- `__version__`, the distribution version, and the README version line
  move to 0.21.1 at version sync. This is a patch version: a
  documentation closure with no behavior change.

## Alternatives considered

- Declare Production Candidate in this ADR: rejected, because the gate
  and the declaration are different acts; this ADR defines the
  criteria so the later declaration is a check against them, not a
  fresh judgment.
- Leave the profile open-ended and judge Production Candidate case by
  case: rejected for the same reason the profile itself was declared
  (ADR-0032) — judgments without a stated, closed basis drift.
- Assert the full crash reconciliation procedure in the wiki test:
  rejected, because the procedure lives in ADR-0033 and the wiki
  carries its summary; the test asserts each fact where it is
  documented.
