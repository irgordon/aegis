# ADR-0014: Bind approval, repository I/O, and evidence to one decision

## Status

Accepted (2026-12-09). Amends ADR-0006, ADR-0010, ADR-0012, and ADR-0013.

## Context

A request can receive several decisions during human review. A filesystem entry can also change between checking a permission and opening the file. Both situations require the consumer to verify exactly what it is about to use.

## Decision

Escalation assembly verifies the fingerprint of the request shown to the human and the policy provenance of the pending decision. The escalation includes the full provenance in its evidence field. Approval validation requires the request and active bundle. It rebuilds the expected escalation using the supplied deadline and compares the entire escalation and its identifier before accepting approval. One boundary call uses the same request snapshot, policy rules, and parsed artifact throughout validation and reevaluation.

The mediator requires POSIX descriptor-relative filesystem operations. It opens each directory beneath the configured root with directory-only and no-follow flags. It inspects the leaf relative to the open parent. Creation uses exclusive creation, modification opens an existing file, and reading uses a read-only descriptor. Each leaf open refuses symlinks. Modification truncates only after verifying that the opened descriptor identifies a regular file. Deployment supplies a trusted root and controls its ancestors and directory relocation during operations.

Decision evidence schema 3 adds the bound task scope identifier to the decision object. Construction verifies the request fingerprint. A mediator result carries the decision that authorized the mediation attempt. Execution evidence construction verifies the complete reconstructed parent record and the decision on the supplied result before assigning the parent identifier.

## Consequences

Pending approvals from before this correction require a fresh escalation and human approval because the escalation identity now covers full provenance. Callers of the standalone validator supply the request and bundle. Historical evidence bytes and identifiers remain readable. New execution evidence requires a schema 3 decision parent so scope can be verified. Execution records retain their existing on-disk schema.
