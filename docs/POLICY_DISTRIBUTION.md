# AEGIS
# Policy Distribution v1.1

## Purpose

This document defines how AEGIS policies are authored, reviewed, packaged, distributed, activated, and rolled back.

## Core Model

AEGIS uses centralized policy authoring and local policy enforcement.

Gateways do not evaluate against live mutable registry state. They evaluate against immutable local policy bundles.

## Distribution Pipeline

The policy distribution path is:

Policy registry -> Review -> Validation -> Signing -> Bundle -> Deployment -> Gateway activation -> Audit provenance

## Central Policy Registry

The registry is the source of truth for policy authoring.

It should contain gateway_policy.yaml, risk_matrix.yaml, manifest.yaml, authority_tiers.yaml, recovery_budgets.yaml, escalation_schema.yaml, metrics definitions, tests, and review history. Authority tiers, recovery budgets, and escalation schema are policy data, not model judgment. Default budget values live in OPERATIONAL_DEFAULTS.md and are copied into recovery_budgets.yaml at bundle build time.

## Review

Policy changes require review because they change what AI systems may do.

Review should consider capability class changes, authority tier changes, recovery budget changes, escalation schema changes, new tool enablement, approval threshold changes, environment scope, credential scope, and rollback impact. A tier change that moves an action from T2 to T1 or from T3 to T2 is a governance change and requires explicit human authorization.

## Validation

Policy validation verifies syntax, schema, tool classification, authority tier completeness, recovery budget bounds, escalation schema completeness with all nine contract fields, deny-by-default behavior, approval requirements, compatibility metadata, and tests.

Invalid policy does not proceed to signing.

## Signed Policy Bundle

A bundle should contain manifest.yaml, gateway_policy.yaml, risk_matrix.yaml, authority_tiers.yaml, recovery_budgets.yaml, escalation_schema.yaml, and checksums. Under the supported deployment profile the bundle is unsigned; integrity is the computed content hash (ADR-0032).

The bundle is immutable once issued.

## Local Enforcement

Gateways load one active policy bundle.

Policy activation occurs only through an approved deployment or controlled activation event.

Runtime silent replacement is prohibited.

## Policy Pinning

Runs are pinned to the policy bundle active when the run starts unless a documented migration protocol exists.

This prevents mid-run governance drift.

## Runtime Polling

Runtime polling may discover available updates.

It must not silently activate new policy.

Allowed uses include telemetry, alerting, readiness warning, and operator notification.

Disallowed uses include automatic enforcement change, silent hot swap, and unreviewed downgrade or upgrade.

## Rollback

Rollback should redeploy a prior immutable bundle.

Rollback must record previous bundle ID, restored bundle ID, operator or deployment identity, timestamp, reason, and authority tier version. Rollback must not silently widen authority by restoring an older looser tier map without review.

## Provenance Requirements

Every decision must include policy version, policy hash, policy bundle ID, authority tier version, signer identity, deployment timestamp, and environment.

## Failure Behavior

The gateway fails closed when a bundle is missing, its computed content hash does not match the operator's expected hash, checksum mismatches, schema is unsupported, wrapper is incompatible, policy is expired, or provenance is missing. Signature validity applies only if a signature scheme is added in a future profile (ADR-0032).

## Final Rule

Policies are centrally governed but locally enforced.

This preserves enterprise control without creating a fragile live authorization dependency.
