# ADR-0045: Governance document restoration

Status: Accepted

## Context

The v1.1.2 release tree references four subordinate governance documents that it does not contain. `docs/GOVERNANCE.md` delegates subjects to them in its Governance Documents section, and `docs/ARCHITECTURE.md` relies on them in body text: the boundary detector's normative definitions are maintained in `governance/BOUNDARY_GOVERNANCE.md`, the feature-admission rules are normative in `governance/FEATURE_GOVERNANCE.md`, and the Deterministic Decision Engine's authority outcomes are defined by `governance/ESCALATION_GOVERNANCE.md`, which Architecture §5 lists as five: ALLOW, DENY, STOP, ESCALATE, BLOCKED. The release gate's governance byte-identity comparison could not cover files the tree omits (Finding 6).

Git history contains no verifiable source for restoration: no commit in this repository has ever tracked a `docs/governance/` path. The candidate text comes from three matching external copies per document, held outside the repository: the operator's supplied originals, the unharnessed reference snapshot, and the v1.0.0 archive snapshot. The three copies of each document are byte-identical. That agreement identifies candidate text; it does not adopt it. Adoption is the operator's act, recorded by this ADR on the operator's approval of 2026-12-12.

A consistency review compared each candidate against the current governing text. AUTHORITY and BOUNDARY are compatible as written. Two passages required rulings:

- ESCALATION defines "four authority outcomes" and never mentions BLOCKED, while Architecture §5 assigns the five-outcome vocabulary to that document and ADR-0004 makes BLOCKED an engine decision on the budget-exhaustion branch (PENDING when a T2 decision exists). GOVERNANCE Rule 4 states the same outcome: when recovery is exhausted and no meaningful human decision exists, the system reports a blocked operation rather than manufacturing a decision.
- FEATURE locates the constitution at "the repository root `GOVERNANCE.md`", a concrete path claim; in the current tree the constitution is at `docs/GOVERNANCE.md`.

The candidates contain no Markdown links, so no link target breaks at the restored location; the only cross-references are plain-text filename mentions, and AUTHORITY's mention of `ESCALATION_GOVERNANCE.md` names a sibling file, which the restored layout satisfies.

## Decision

1. **Restore the four documents at `docs/governance/`.** AUTHORITY and BOUNDARY are adopted byte-for-byte at their candidate digests. ESCALATION and FEATURE are adopted with the two narrow amendments in Decision 2 and Decision 3 and are pinned at their adopted digests. The parent governance and architecture documents need no edits; their references resolve once the files land.
2. **ESCALATION gains BLOCKED as the fifth outcome.** "AEGIS uses four authority outcomes" becomes "AEGIS uses five authority outcomes", the four existing entries are retained, and a BLOCKED entry is added: "When recovery is exhausted and no meaningful human decision remains, preserve the evidence and stop the operation." The wording restates GOVERNANCE Rule 4 and ADR-0004's exhaustion branch. The amendment introduces no new runtime state or transition: ADR-0004 already specifies PENDING when a T2 decision exists, and the existing escalation triggers are unchanged.
3. **FEATURE's locator is corrected.** "The repository root `GOVERNANCE.md`" becomes "`docs/GOVERNANCE.md`". The precedence rule itself is unchanged.
4. **Precedence is recorded, not changed.** `docs/GOVERNANCE.md` delegates subjects to the four documents and retains constitutional precedence in a conflict. Within their subjects, BOUNDARY's definitions and FEATURE's admission rules are expressly normative. The reference lists alone give no statement in the four files constitutional rank.
5. **The release gate pins the adopted bytes.** The existing release-gate test verifies the four repository files against literal adopted SHA-256 values, computed from repository bytes alone, with no dependency on any path outside the repository. This ADR entered the ADR-0044 inventory as Proposed in the implementation change and is recorded there as Accepted on acceptance.

## Digests

| Document | Candidate SHA-256 | Adopted SHA-256 |
| :--- | :--- | :--- |
| AUTHORITY_GOVERNANCE.md | `8b8005dd264d5d93157ba191c0bbe296860c70dffe4672e83e8b2471846729ac` | `8b8005dd264d5d93157ba191c0bbe296860c70dffe4672e83e8b2471846729ac` |
| BOUNDARY_GOVERNANCE.md | `226000d1b14bddcca0b1ef2e60d382db46c55f99a17d0e322aa9fba35275fd8d` | `226000d1b14bddcca0b1ef2e60d382db46c55f99a17d0e322aa9fba35275fd8d` |
| ESCALATION_GOVERNANCE.md | `37ce882ca87143de4fee1eb0d889b3381052da4f4a51bb057ea0d276ea072559` | `7901f9c1570dfb2e002c5407df879b2bdd34dc1ee3471dd6f5ec963235cd5078` |
| FEATURE_GOVERNANCE.md | `12c732c1fee5676dc1a614a996b5acab4930b655a4b2242a9e652b0ac7665900` | `9fb1b2a63e8a22dd1104d7cc1ea72b6ef108cf5a44008f22a167d6cd60c8da8b` |

The candidate digests are the SHA-256 of each document in each of the three external copies, identical across all three. The adopted digests were computed independently from the restored repository files after the amendments. The first two pairs match, as required. The source-to-adopted differences for the amended pair are exactly the Decision 2 and Decision 3 changes and are reproduced in the implementation review.

## Implementation run

The four documents were copied from the operator's supplied originals and the two amendments applied. The adopted digests above were computed from the restored files and match an independent recomputation; the source-to-adopted differences for ESCALATION and FEATURE are exactly the Decision 2 and Decision 3 changes. The full suite passed 372 tests on Python 3.15.3 and Bash 5.3.20, with the toolchain pin check, ruff lint and formatting, strict mypy, and the no-comments check green. The digest helper was exercised directly against a scratch copy: the intact directory reports no failures, one appended byte to BOUNDARY produces a named digest mismatch, and a removed FEATURE produces a named missing-file failure. This ADR remained Proposed pending the operator's review; Finding 6 remained open until acceptance.

## Acceptance

The operator accepted this ADR on 2026-12-12. His independent verification, run in his own checkout, confirmed the submitted files against the recorded digests: AUTHORITY and BOUNDARY match the candidate hashes byte-for-byte, and reversing only the approved edits to ESCALATION and FEATURE in memory recovered the exact candidate hashes, establishing that the fifth BLOCKED outcome and the corrected `docs/GOVERNANCE.md` locator are the complete changes. His gate run passed 372 tests with no failures or skips on the pinned toolchain, with ruff lint and formatting, strict mypy, and the no-comments check green, and in a scratch copy the digest check named both a one-byte change to BOUNDARY and a missing FEATURE file. The three-copy provenance rests on the workspace comparison recorded in the Context. On acceptance, this ADR's declaration and its inventory entry changed to Accepted together, the wiki and changelog were aligned, and the acceptance gate was rerun on the acceptance state. ADR-0041 remains Proposed, and its landed-file hash discrepancy remains separate.

## Consequences

The documents the constitution and architecture cite are present in the tree, at bytes the release gate verifies on every run. A future edit to any of the four files fails the gate until its new digest is adopted through the same operator process that adopted these. Finding 6 closes on acceptance of this ADR. The ADR-0041 landed-file hash discrepancy is a separate matter and is untouched by this change.
