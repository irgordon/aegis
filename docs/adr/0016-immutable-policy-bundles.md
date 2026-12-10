# ADR-0016: Own policy rules and compute bundle provenance

## Status

Accepted. The issuer assigns a new bundle ID and version when issuing changed rules. AEGIS computes the policy hash from the bundle it will evaluate.

## Context

Policy enters runtime only as an immutable bundle. Decisions must be reproducible from the policy version and other direct facts, the mediator must execute the action that was checked, and every decision must identify the policy that actually decided it. [Policy trust boundary](../TRUST_BOUNDARIES.md#policy-boundary) · [INV-006](../INVARIANTS.md#inv-006-authorization-decisions-are-deterministic) · [INV-011](../INVARIANTS.md#inv-011-the-checked-action-is-the-executed-action) · [INV-014](../INVARIANTS.md#inv-014-every-repository-decision-is-attributable)

The former boundary copied the rules at the start of each request. That protected one call. A change to the caller’s dictionary between calls could give the next request different rules under the same hash, version, and bundle ID.

## Decision

A bundle copies the caller’s mapping and its frozen rule values, checks that every key equals the corresponding rule’s declared tool name, then exposes the owned mapping through a read-only view. The bundle also owns frozen budget and provenance values. The boundary keeps the request snapshot and removes the per-request bundle copy. Evaluation, approval reevaluation, and evidence use provenance from the same immutable bundle.

| Construction path | Validation and ownership |
| --- | --- |
| Direct `PolicyBundle(provenance, rules, recovery_budget)` | Copies the rules and rejects a disagreement between the mapping key and the rule’s tool with `ValueError`. |
| `PolicyBundle.from_dict(data)` | The serialized rules field is a list. The parser rejects a keyed mapping and duplicate tool names. It derives the key from each declared tool and calls the same constructor. |
| `dataclasses.replace` and `copy.replace` | Construct a new bundle. Replacement rule mappings undergo the direct constructor’s checks. |
| `copy.copy`, `copy.deepcopy`, and trusted Python pickle restoration | Restore the three constructor fields through the same constructor, including the dictionary state produced by earlier Python copies or pickles. Restoration over an initialized bundle is rejected. The project’s policy-data loader remains `from_dict`. |

### Hash format

After the rules are frozen, AEGIS hashes the UTF-8 bytes of the prefix `aegis:policy-bundle:v1\n` (ending in one newline) followed by canonical JSON. The payload has three keys:

- `provenance` contains the bundle ID, policy version, signer identity, deployment timestamp, and environment under their existing field names. The input `policy_hash` is excluded from the digest.
- `rules` is keyed by tool name. Each value includes the declared tool, capability class, authority tier, and safer-path rationale. Enum values use their wire strings and absent values use JSON null.
- `recovery_budget` contains every budget field. The cost and elapsed-time limits use Python’s `float.hex()` strings for reproducible numeric encoding. Budget validation retains its existing behavior.

The stored value is `sha256:` followed by the lowercase hex digest. Canonical key ordering makes rule insertion order immaterial. The existing input format still requires a nonempty legacy hash field. Its contents are superseded by the computed hash. [Canonical serialization](0006-evidence-record-contract.md)

## Consequences

Assigning to `bundle.rules[tool]` raises `TypeError`. An issuer changing rules must provide a new ID and version and construct a new bundle. The issuer enforces uniqueness across issuances. AEGIS independently binds the contents of each instance. New decisions and evidence carry the computed hash. Previously assembled escalations whose provenance differs require fresh approval under the existing escalation-binding contract. [ADR-0014](0014-approval-execution-binding.md)

## Verification record

Before the first project edit, `scripts/check_toolchain.sh` passed for Python 3.15.3 and Bash 5.3.20. The v0.9.0 baseline passed all 213 tests. After implementation, the same check passed and all 216 tests passed. After synchronizing the package metadata and README to v0.9.1, the closure run again passed the toolchain check and all 216 tests, with zero failures or skips. The suite command was `python3.15 -B -m pytest -q -ra -p no:cacheprovider`.

The Python source archive was checked against the published SHA-256 before compilation. At closure the archive was checked again, and the installed interpreter matched the local build output byte for byte by SHA-256. The executable digest identifies this macOS arm64 build. [Python 3.15.3 release](https://www.python.org/downloads/release/python-3153/)

| Artifact | Verified SHA-256 |
| --- | --- |
| Python-3.15.3.tar.xz | `56662f9aa410e0477977b21dcda5f81884e5e0083c915e7259d2f4ccde4fb1a8` |
| Installed python3.15 executable | `ce34a390237f88356f31d6e9e0f7d88d7fc9efe79ca86680973c3e62c2f2429b` |

The fresh test-tool download timed out during provisioning. Python 3.15.3 loaded pytest from the existing test environment. Ruff and mypy were also reused for their respective checks. Independent wheel verification took place at closure. Each reference wheel matched its PyPI SHA-256, and its installed payload files matched the wheel byte for byte. The comparison excluded directory entries and installer-managed RECORD files.

| Reference wheel | PyPI and local wheel SHA-256 | Installed files matched |
| --- | --- | ---: |
| pytest-9.2.0-py3-none-any.whl | `07acdcf88ec174f907dc01af70bf52d49b014bbab03faeeade31c96b18c2e588` | 89 |
| ruff-0.17.6-py3-none-macosx_11_0_arm64.whl | `9fbddc08577592e283c265d865e0182de6e33db185494db7b06290d989d888e5` | 8 |
| mypy-2.4.1-cp315-cp315-macosx_11_0_arm64.whl | `db599d03e7d60d15f2e0a11665c18bc52a88699fcab990fdf8cecd5be8ac801c` | 1471 |
