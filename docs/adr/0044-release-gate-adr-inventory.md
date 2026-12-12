# ADR-0044: Release-gate ADR inventory

Status: Accepted

## Context

Finding 4 (release-gate ADR completeness). The release gate in
`tests/test_production_candidate.py` discovered ADR files by
glob, kept those numbered 0001–0040, and asserted "Accepted"
appeared in the first fifteen lines. It asserted a property of
the files it found, never the completeness of the set: a deleted
ADR produced no assertion at all, a renamed or misnumbered file
fell out of the numeric filter, duplicate numbers were never
noticed, and ADR-0042 and ADR-0043 — both Accepted and released —
sat outside the range the gate examined, so the range constant
had already drifted from the record it was meant to enforce. A
mention of "Accepted" anywhere in the head satisfied the check;
the declared status was never parsed.

## Decision

1. **Reviewed literal inventory.** The gate compares the
   Markdown filenames in `docs/adr/` against an explicit
   filename-to-status map in the test, excluding exactly
   `README.md` and `0000-template.md`. Missing and unexpected
   names are both reported. Full filenames catch a changed slug,
   a malformed prefix, or an extra file claiming an existing
   number.
2. **Heading agreement.** Each file's `# ADR-NNNN:` heading must
   carry the number in its filename, so two documents whose
   contents were exchanged are detected even when both are
   Accepted.
3. **Parsed status.** The gate scans the whole document for
   structural status declarations — every `Status: …` line and
   every `## Status` section, whose value is its first nonblank
   line — and requires exactly one; its leading word is the
   declared status. Qualifiers are part of the record
   (`Accepted for v1.1.0`, `Accepted.`) and do not change the
   leading word. A missing declaration, more than one
   declaration, or an unexpected leading word is rejected, and
   no positional cutoff applies: a declaration is structural
   wherever it appears. Fenced code blocks are examples, not
   document text: declarations are located outside them, and a
   `## Status` section's value is likewise read outside them.
   A mention of "Accepted" elsewhere in the document cannot
   satisfy the gate.
4. **Expected statuses.** 0001–0045 Accepted. When ADR-0044
   was accepted, the inventory required ADR-0041 to be present
   and Proposed. On 2026-12-12, the operator adopted the
   corrected ADR-0041 design, and its declaration and inventory
   entry changed to Accepted together. The gate continues to
   reject a missing ADR or a status that differs from the
   inventory. ADR-0044 was included as Proposed during review.
   Its declaration and inventory entry advanced to Accepted
   together.

## Alternatives considered

- **Extending the range to 0001–0043.** Fixes today's drift but
  keeps every other defect: deletion still invisible, the next
  ADR drifts the constant again, and ADR-0041's Proposed status
  would need an exemption the range cannot express.
- **Deriving the expected set from the directory.** Recreates
  the defect: whatever is present becomes whatever is expected.
  The inventory is a reviewed literal precisely so that the
  record the gate enforces is a decision, not a discovery.

## Acceptance gate

Per the standing rule for stateful work, this ADR records its
own verification artifacts.

- **Invariants before edit:** `tests/test_production_candidate.py`
  passed (3 tests) on the v1.1.1 tree before any change.
- **The old check accepts an incomplete copy (recorded before
  the fix).** In a scratch copy of the v1.1.1 tree with
  `docs/adr/0039-publication-durability.md` deleted, the released
  `test_release_gate` passed — the missing ADR produced no
  assertion, exactly the Finding 4 defect.
- **New regression:** `test_release_gate_rejects_an_incomplete_adr_inventory`
  copies the ADR directory to a temporary path, verifies the
  intact copy passes the same helper `test_release_gate` uses,
  removes `0039-publication-durability.md` from the copy, and
  requires a rejection naming that file. One collected test; the
  suite count rises from 371 to 372.
- **Release gate.** Implementation run while this ADR is
  Proposed: the full suite at v1.1.2 passed 372 tests in 1.72s
  (371 baseline + the one inventory regression) on the pinned
  toolchain, with ruff, format, strict mypy, and the no-comments
  check green; the same count is recorded in the changelog entry
  for this version.

## Review corrections (2026-12-12)

The operator's review held this ADR at Proposed with two
findings; both are corrected here.

1. **The first status won (Blocking).** The parser returned the
   first declaration inside a fifteen-line window, so a document
   carrying `Status: Accepted` and a `## Status` section
   declaring `Proposed` read as Accepted, and a sole declaration
   past line fifteen read as none — both violating Decision 3.
   The parser now scans the whole document and requires exactly
   one structural declaration (Decision 3 as amended above);
   every ADR in the tree carries exactly one, verified by scan
   before the change. The inventory regression is extended in
   place: a conflicting `## Status` section appended to
   ADR-0040's copy is rejected naming that file, and ADR-0043's
   declaration pushed to line 17 is still read. Fail-without-fix:
   with the first-wins parser restored in a scratch copy, the
   extended regression fails. The suite count stays 372.
2. **An empty ADR lost its diagnostic (Minor).** The heading
   check indexed the first line unconditionally, so a zero-byte
   file raised `IndexError` and stopped the helper before it
   could name the file or report other failures. An absent first
   line is now a heading mismatch, and the helper continues.
3. **Fenced examples counted as declarations.** The scanner read
   raw lines, so ADR-0040's only `Status: Accepted` line moved
   inside a fenced code block still satisfied the gate, and a
   fenced `Status: Proposed` example beside the real declaration
   counted as a second one. The scanner now tracks fenced blocks
   (``` or ~~~) and ignores their contents both when locating a
   declaration and when reading a `## Status` section's value
   (Decision 3 as amended above). The regression is extended in
   place on a fresh copy: a fenced example beside the real
   declaration produces no failure for ADR-0040, and the
   declaration moved inside a fence reports
   `0040-verified-ci-restore.md: no status declaration`.
   Fail-without-fix: with fence awareness removed in a scratch
   copy, the extended regression fails. The suite count stays
   372.


## Acceptance

The acceptance review found that a shorter marker could end a longer fence
prematurely. The scanner now retains the opener and requires a closing run
of the same character at least as long, followed only by optional whitespace.
The existing regression covers both declaration lookup and section values.
The local acceptance gate at v1.1.2 passed all 372 tests, the toolchain pins,
Ruff lint and formatting, strict mypy, and the no-comments check.
