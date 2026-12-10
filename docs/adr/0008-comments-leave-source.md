# ADR-0008: Comments leave executable source

## Status

Accepted (2026-12-08, Ian's ruling, applied repository-wide as v0.4.1)

## Context

Executable source accumulated implementation comments: inline rationale, ADR cross-references, and tool suppression comments. Ian ruled that rationale has governing homes — ADRs for decisions, invariants, security boundaries, failure semantics, and tradeoffs; CHANGELOG.md for released behavioral or contract changes — and that source should carry code and contract documentation, not narration. This also supersedes the earlier AEGIS convention of ADR references in production comments.

## Decision

- **No implementation comments** in Python source, tests, shell scripts, or configuration files (where removal does not change behavior). Inline suppression comments are removed too, except where a tool mechanically requires one; comment-dependent suppressions are replaced with configuration or structural fixes.
- **Docstrings are not comments.** A docstring stays when it defines a callable contract: parameters, return behavior, exceptions, invariants, or security boundaries — for example the integrity-not-authenticity boundary in `aegis.evidence`'s public documentation, which prevents misuse (ADR-0007 remains the authoritative rationale). Docstrings that merely narrate implementation or duplicate an ADR are removed.
- **Rationale is preserved, not copied.** Comments are not transcribed verbatim into ADRs; the governing decision is what moves. Existing ADRs already carry the decisions the removed comments pointed at (notably ADR-0003 for the FSM and ADR-0005 for the sentinels).
- **Enforcement is deterministic.** `scripts/check_no_comments.py` rejects comment tokens in Python files (via the tokenizer, so strings and docstrings are never mistaken for comments) and comment lines in shell scripts and TOML configuration. The only allowlist is mechanically required syntax: a line-1 shebang and a Python encoding declaration. The check runs with the phase verification gates.

## Consequences

- Source reads as code plus contracts; anyone seeking a "why" goes to the ADR index or the CHANGELOG.
- A future need for an inline suppression requires either a structural fix or a mechanically-required directive that the check's allowlist names explicitly.
- This is a patch-level cleanup (v0.4.1): no contract or runtime behavior changes.
