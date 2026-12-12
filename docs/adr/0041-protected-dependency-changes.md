# ADR-0041: Protected dependency changes on an already writable path

## Status

Accepted (2026-12-12). The operator adopts this design as written, in the corrected text on `main` at commit `24683f3766dd55dd58ecdc160a1b0328106942f6`, SHA-256 `7b139134958607374c8cc30c0c57af77eb57fe92e3c82a5e99f663a6aa2f085a`. This is a present-day adoption of the corrected text; the provenance of the original line-61 substitution remains unverified, as recorded in ADR-0042. Implementation was specified and accepted separately in ADR-0042.

## Context and authority

An ordinary file grant identifies where a task may write. On a writable manifest, a description edit and a dependency change have different authority requirements. This ADR specifies the detector rule and its authority source for this increment. The operator approves the rule, selects the existing manifest and protected field in trusted immutable policy, grants ordinary path permission through task scope, and grants protected-action authority through bound human elevation. Request parameters supply proposed content and cannot grant either permission. The release does not contain `docs/governance/BOUNDARY_GOVERNANCE.md`; this design does not rely on that reference. [Governance](../GOVERNANCE.md#architecture-expansion) · [Architecture](../ARCHITECTURE.md#core-architectural-components) · [Production gate](../ROADMAP.md#production-gates-for-v100)

## Detector contract

For a rule configured on an existing repository-relative [pyproject.toml](../../pyproject.toml), compare the parsed values of `[project].dependencies` in the checked file and proposed complete file. Use sets of literal TOML dependency strings. Addition, removal, or replacement of a member is the protected action. Reordering, changes to comments or TOML layout alone, and changes solely to the project description do not trigger this rule. The comparison does not resolve packages or judge whether a dependency is desirable.

An absent static dependency list in an otherwise interpretable project table denotes an empty set, so adding the first or removing the last dependency is observable. If inspection fails, TOML is malformed, the project table or list has the wrong shape, or dependencies are declared dynamic and their value cannot be established from these documents, return **indeterminate**. A configured existing target that disappears during inspection also fails closed. Never treat failure to determine the dependency set as an empty set.

| Detector result | Decision when ordinary modification is otherwise allowed |
| --- | --- |
| Ordinary edit | Continue under the existing policy, task scope, invariants, and evidence requirements. |
| Protected dependency change | Require valid human approval for this exact change before mutation. Missing approval follows the existing pending/elevation path. |
| Indeterminate | Deny before mutation and record the field or inspection stage and reason. Preserve the target. |

Reject the shortcut of classifying every write to the manifest as protected: it would elevate the ordinary description edit and would never establish that the detector distinguishes changes within one file.

## Authorization, evidence, and enforcement

1. **Check ordinary authority first.** The boundary establishes the applicable task scope and policy for the exact operation. Inspection is mediator-owned and limited to the authorized target for this check; it grants no caller-visible read capability. Deny and prohibition take precedence. Neither an ordinary allow nor a protected approval can enlarge the other grant.
2. **Describe exactly what the human approves.** Bind a stable protected-action identifier, normalized repository-relative path, configured rule identity under the active policy hash, and separate SHA-256 digests of the checked and proposed file bytes. Bind this tuple into the escalation identity that the approval references alongside the existing request, repository/operation and scope bindings as applicable. Present the path and the added and removed dependencies to the human. A generic approval of the write tool cannot satisfy this rule. Hash the exact byte sequences even when the detector compares parsed sets.
3. **Record the basis for the decision.** Decision and approval evidence must connect the action, path, rule, both digests and the granting authority to the existing decision/approval chain. If inspection is indeterminate, record available facts and identify which fact was unavailable; never manufacture its digest. An approved protected write requires confirmed prerequisite evidence before repository mutation. Execution evidence must remain attributable to that same decision. The store remains responsible for persistence.
4. **Guard the checked action through mutation.** Use a mediator-held, deployment-enforced lock on a stable repository lock identity covering the target path, including replacement and rename. All writers capable of affecting the target or its path binding must participate or be excluded by the deployment. A lock solely on an open target inode cannot exclude replacement of its directory entry. Retain existing descriptor-relative, no-follow containment checks. Under the guard, verify target identity and checked bytes, revalidate the proposed bytes and applicable rule, and hold the guard through the write. No truncation or creation may precede these checks. The evidence-store lock protects a different resource.
5. **Handle a human wait without an open lock.** Initial inspection may release the repository guard to await approval. On dispatch acquire it again and repeat inspection and binding checks. A change of target, checked digest, proposed digest, or rule invalidates the earlier check. Stop before mutation and require a fresh determination and any approval it requires. Ordinary edits on the configured path need the same protection against stale classification. If the deployment cannot guard the interval, decline the configured write; a final hash comparison alone cannot establish INV-011. [Execution invariants](../INVARIANTS.md#inv-011-the-checked-action-is-the-executed-action)

## Compatibility and limits

The proposed policy extension is an optional `protected_actions` field. An existing valid bundle without the field retains its behavior, with an empty protected list; preserve its existing computed hash and serialized projections. Enforcing this rule requires an operator-issued new bundle with a new ID and version, whose computed hash includes the configured rule. A loader that predates the extension is expected to reject a bundle containing the new key under ADR-0020.

Protected-action evidence fields are additive and optional. Existing fields keep their meanings; preserve historical bytes and IDs and avoid adding empty fields to legacy record projections. For an applicable protected change, the new bindings are mandatory for authorization even though the evidence format also serves ordinary operations. The implementation ADR must settle versioned serialization, approval binding and old-reader behavior before assigning a release. A new required policy field or an incompatible evidence or interface change requires a major version and a separate ADR. [Interface freeze](0032-supported-deployment-profile.md) · [Strict policy loading](0020-strict-policy-fields.md)

## Implementation ownership verified against the release tree

| Role | Exact path and responsibility for later scoping |
| --- | --- |
| Detector | Proposed new `src/aegis/boundary_detector.py`. No dedicated detector exists at the base commit. Pure comparison of supplied bytes and configured rule. |
| Scope | [src/aegis/scope.py](../../src/aegis/scope.py) owns the ordinary path grant. |
| Policy | [src/aegis/engine.py](../../src/aegis/engine.py) loads and hashes the bundle and decides authority. |
| Coordination | [src/aegis/boundary.py](../../src/aegis/boundary.py) coordinates inspection, decision, approval and prerequisite evidence before dispatch. |
| Repository I/O | [src/aegis/mediator.py](../../src/aegis/mediator.py) owns guarded inspection, revalidation and mutation. |
| Elevation and binding | [src/aegis/escalation.py](../../src/aegis/escalation.py), [src/aegis/approval.py](../../src/aegis/approval.py), and [src/aegis/operation_provider.py](../../src/aegis/operation_provider.py) are the existing escalation, approval and operation-binding sites. |
| Evidence | [src/aegis/evidence.py](../../src/aegis/evidence.py) constructs decision evidence; [src/aegis/execution_evidence.py](../../src/aegis/execution_evidence.py) binds execution evidence to its parent. [src/aegis/storage.py](../../src/aegis/storage.py) is the evidence store. Its lock supplies no repository-file guarantee. |

## Acceptance evidence required of the implementation ADR

Use the public boundary and a real temporary repository. Hold the ordinary path grant constant.

1. A description-only edit succeeds. Formatting and list order alone leave the dependency set unchanged.
2. A dependency change stops before mutation without the protected grant, including when only generic tool approval is supplied.
3. Approval bound to the exact dependency change permits the write. The persisted records identify the rule, path, both digests, and authority.
4. An intervening target change after approval causes the mediator to stop before truncating or writing. Verify the intervening bytes survive, and demonstrate the guard covers final inspection through mutation.
5. Indeterminate inspection or parsing yields a denial with a reason and leaves the original file intact.

This design covers only static project dependencies in an existing configured manifest. Optional dependencies, lockfiles, migrations, public interfaces, the missing governance document, and the separate serialization, CI and release-gate findings remain outside scope. The broader protected-change production gate stays open.
