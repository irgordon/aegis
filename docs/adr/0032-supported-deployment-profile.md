# ADR-0032: Supported deployment profile

Status: Accepted
Date: 2026-12-10

## Context

No deployment profile existed. `docs/TOOLCHAIN.md` pins the build and
verify toolchain (ADR-0001), `docs/OPERATIONAL_DEFAULTS.md` carries
retention and recovery defaults with an override mechanism, and
`docs/POLICY_DISTRIBUTION.md` describes activation expectations, but no
document declared the supported deployment: operating system, filesystem
and store location, operator model, frozen interfaces, or backup and
recovery expectations. Without a declared profile the remaining work
cannot be judged: operator documentation cannot be complete against a
profile that does not exist, deferred items cannot be judged as release
blockers or documented limitations, and upgrade, recovery, security, and
operational review have no target.

Part of the profile is declaration, not selection. The toolchain is
already pinned by ADR-0001, and the implementation already fixes a
single-writer filesystem store, local-only operation, no network
surface, and a stdlib-only runtime. This ADR settles what is genuinely
open (operator model, frozen interface list, backup and recovery
expectations) and declares the rest.

`docs/POLICY_DISTRIBUTION.md` also spoke of invalid signatures failing
closed, but the implementation has no signature scheme: integrity is the
computed content hash only (ADR-0016). The profile is where that tension
is resolved as a judgment.

## Decision

1. Supported deployment: Ubuntu 24.04 base, Python 3.15.3, Bash 5.3.20,
   as pinned in `docs/TOOLCHAIN.md`. Other operating systems and versions
   are not supported and not tested. The evidence store is a directory
   path supplied by the operator, on a local POSIX filesystem, not a
   network filesystem and not an object store. No concurrent writers.
2. Operator model: a single operator, local, who owns the store, owns
   the policy bundles, and owns approvals. No service mode, no remote
   operator, no multi-tenancy. The operator supplies the bundle, runs
   the workflow, and owns the evidence store.
3. No network surface: AEGIS makes no network calls; there is no
   service and no API server. Mediation is in process. The runtime uses
   the standard library only, with no third-party dependencies.
4. Frozen interfaces: the following are frozen for this profile, meaning
   no breaking change without a major version and an ADR: the
   `ExecutionBoundary` run path, `EvidenceStore` `put` and `get`,
   `RepositoryMediator`, the policy bundle format (hash, rules, and
   budgets), the evidence record format (decision, approval, intent,
   execution, and outcome records), and the orchestrator FSM contract,
   including Running to Blocked. This ADR declares the freeze commitment;
   it changes no code.
5. Backup and recovery expectations: the store is a directory of
   content-addressed files. Backup is a filesystem copy of the store
   directory while no writer is active. Recovery is restore of that
   copy, then verification of record hashes before use. Unconfirmed
   writes that returned `STORAGE_FAILURE` are not treated as committed
   (ADR-0029). Retention and recovery defaults from
   `docs/OPERATIONAL_DEFAULTS.md` apply, with its override mechanism. No
   live backup, no incremental backup, and no point-in-time recovery is
   claimed.
6. Signing judgment: unsigned bundles with content-hash integrity are
   the declared supported mode for this profile. The bundle hash is a
   pure function of bundle content, computed at construction
   (ADR-0016); decisions and records carry the computed hash, and a
   tampered bundle can never present under the original hash. Detection
   is by comparison against the operator-held expected hash. Signing is
   deferred as a documented limitation of this local single-operator
   profile, not a release blocker; it would become a blocker for a
   future distribution profile in which bundles travel to untrusted
   operators. `docs/POLICY_DISTRIBUTION.md` is corrected to match:
   invalid-signature language is replaced with the computed-hash
   requirement, and signature validity applies only if a signature
   scheme is added in a future profile. The `signer_identity` provenance
   field is unchanged; it is an identity string, not a signature scheme.

This ADR authorizes nothing to build. Signing, rollback execution,
crash reconciliation, a concrete checkpoint backend, and a
filesystem-backend exclusive claim remain deferred, to be judged one by
one against this profile.

## Consequences

- The profile is the target for operator documentation, upgrade and
  recovery validation, and the security and operational review. Those
  remain Production Candidate work and are not started by this ADR.
- Deferred items are now judgeable: each is either a blocker to build
  for this profile or a documented limitation of it. The signing
  judgment above is the first such judgment; the checkpoint backend,
  crash reconciliation, rollback execution, and exclusive claim are
  judged after the profile on the same basis.
- Three tests in `tests/test_profile.py` prove the declared facts that
  are behavioral: the package imports no network modules; an unsigned
  bundle loads and evaluates with no signature required, and tampering
  with any content changes the computed `policy_hash` so the tampered
  bundle cannot present under the original hash; and a copied store
  directory restores with every record retrievable and verified, while
  one tampered byte reads back `INTEGRITY_CONFLICT`. The operator model
  and the interface freeze are declarations, not behavior, and carry no
  test.
- No source changes; no behavior changes. `__version__`, the
  distribution version, and the README version line move to 0.20.2 at
  version sync.

## Alternatives considered

- Declare no profile and judge Production Candidate items case by case:
  rejected, because without a declared profile each judgment has no
  stated basis, and operator documentation and security review have no
  target.
- Make signing a release blocker for this profile: rejected, because
  for a local single-operator deployment the computed content hash plus
  the operator-held expected hash provides the integrity the profile
  needs; authenticity against untrusted distribution is a property of a
  future profile, not this one.
- Claim a load-time rejection for tampered bundles in the profile
  tests: rejected, because the constructor recomputes the hash rather
  than comparing a supplied one (ADR-0016), so that claim would be
  false; the profile states the guarantee the code actually provides.
