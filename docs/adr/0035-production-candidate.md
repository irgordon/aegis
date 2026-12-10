# ADR-0035: Production Candidate

Status: Accepted
Date: 2026-12-10

## Context

ADR-0034 closed the supported deployment profile and defined the
Production Candidate gate: the full suite passes, version sync is
verified, no ADRs are open, the exclusive claim is enforced, the
limitations and the backup procedure are documented, the frozen
interfaces are unchanged, and the toolchain pins are unchanged. At
v0.21.1 every criterion holds. This ADR declares the Production
Candidate against that gate. It changes no behavior and starts no new
work.

## Decision

1. Production Candidate is v1.0.0-rc1, based on v0.21.1: profile
   closed (ADR-0032, ADR-0033, ADR-0034), exclusive claim enforced,
   limitations documented, gate criteria holding. No new behavior.
2. Production Candidate means: all ADRs 0001 through 0034 are
   Accepted, the profile is closed, the ADR-0034 gate criteria hold,
   the full suite passes, version sync is verified, and the
   documentation is complete.
3. Production Candidate does not mean production release. It means
   candidate for v1.0.0, subject to final verification and a separate
   approval for v1.0.0. v1.0.0 is not yet released.
4. No new work in this ADR: no new features, no new behavior, no new
   deferred items. Any work after Production Candidate requires a new
   ADR.
5. Documentation: the wiki and the changelog record the Production
   Candidate status, with the explicit statement that v1.0.0 is not
   yet released.

## Consequences

- Because the gate test asserts the candidate version, the version
  move to 1.0.0-rc1 in the distribution version, the package version,
  and the README lands with this ADR's implementation rather than
  after review; the acceptance step re-runs the pin check and the full
  suite at the declared version before this ADR is marked Accepted.
- One test, `tests/test_production_candidate.py`, asserts the gate
  criteria that are assertable inside a test: version sync across the
  distribution version, the package version, the README, and the
  changelog heading; ADRs 0001 through 0034 all Accepted (this ADR,
  still Proposed, is correctly outside that range); and the wiki's
  Production Candidate statement, including that v1.0.0 is not yet
  released. The remaining criteria are established by the gate
  sequence around the test, not inside it: the full suite passing is
  proven by the run the test sits in, the toolchain pins by the pin
  check, and the frozen interfaces by the existing architecture and
  behavior tests. All behavior is covered by the ADR-0032, ADR-0033,
  and ADR-0034 tests and the suites behind them; this ADR adds no
  behavior.
- The next step after this ADR is the v1.0.0 decision itself: final
  verification against the same gate, then a separate approval. This
  ADR does not schedule, scope, or authorize it.

## Alternatives considered

- Declare v1.0.0 directly: rejected, because the candidate stage
  exists to separate "the gate holds" from "release"; collapsing them
  would make the release decision carry verification it should only
  check.
- Hold the version at 0.21.x until v1.0.0: rejected, because the
  candidate needs its own version identity for the final verification
  to run against; 1.0.0-rc1 is that identity, and it claims candidacy,
  not release.
- Assert all eight gate criteria inside the gate test: rejected,
  because several criteria (suite passing, pins, frozen interfaces)
  are properties of the gate sequence and the existing test suite, not
  of a single test; the test asserts what a test can honestly assert.
