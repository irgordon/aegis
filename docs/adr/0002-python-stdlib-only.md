# ADR-0002: Python reference implementation, standard library only at runtime

## Status

Accepted (2026-12-08, as part of Ian's Phase 0 approval)

## Context

The governance documents do not name an implementation language. AEGIS needs one reference implementation whose behavior defines the contracts, and its runtime dependency surface is part of its authority boundary: every runtime dependency is code the gateway trusts without a human decision.

## Decision

- The reference implementation language is **Python**, on the pinned toolchain (ADR-0001).
- The runtime uses the **Python standard library only**. No third-party runtime dependencies.
- Development tools (pytest, ruff, mypy) are permitted; they never ship in or are imported by the runtime package.
- Untrusted input is parsed once at the boundary into strict domain types; loose payload types never enter the core.

## Consequences

- Adding a runtime dependency requires a new ADR superseding this one, plus explicit human approval.
- The contracts in `src/aegis/` (API types, policy types, the FSM) are expressed with dataclasses, enums, and typed validation from the standard library alone.
