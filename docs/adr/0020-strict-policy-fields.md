# ADR-0020: Reject unknown policy fields before evaluation

## Status

Accepted for v0.11.0 after the verified post-sync full suite passed all 267 tests. [Release verification](../../CHANGELOG.md#0110---2026-12-09)

## Context

The policy loader previously read the fields it understood and discarded any others. An informational note and a restriction intended for a newer gateway could both disappear during parsing. ADR-0016 then correctly hashed the resulting bundle, but its digest could not reveal what the loader had discarded. The policy format has no extension namespace for distinguishing annotations from enforcement instructions. [Policy compatibility](../POLICY_ENGINE.md#compatibility) · [Immutable policy bundles](0016-immutable-policy-bundles.md)

## Decision

`PolicyBundle.from_dict()` checks the keys of the top-level bundle, every rule in the `rules` list, and the `recovery_budget` object. Any unrecognized key invalidates the whole input. The loader raises `ValueError` naming the key and its location (`bundle`, a zero-based `rules[index]`, or `recovery_budget`) before it returns a bundle.

The check limits which keys may appear. Existing rules determine which keys are required and which values are valid. For example, a rule may omit its capability class or authority tier; evaluation denies that incompletely classified action. Duplicate tool names and invalid budget values retain their existing errors.

## Consequences

Callers must remove extra metadata from the policy payload. Authors who need an unsupported restriction must keep the policy out of use until the gateway can enforce it. Removing a required restriction just to make the payload load would change the policy.

Valid inputs retain their existing round-trip behavior, computed hashes, and decision semantics. `policy_version` continues to identify the issuer's policy version. Schema negotiation and policy activation remain separate decisions.
