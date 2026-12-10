# ADR-0001: Toolchain pins — Python 3.15.3, Bash 5.3.20

## Status

Accepted (2026-12-08, at Ian's direction)

## Context

AEGIS starts from a toolchain with no known unpatched vulnerabilities. On 2026-12-08 the environment did not meet that bar: the installed Python was 3.15.0, which lacks the security fixes shipped in 3.15.1, 3.15.2, and 3.15.3 (among them bundled libexpat CVE fixes, http.cookies CVE-2026-16052, http.cookiejar CVE-2026-124249, tarfile CVE-2026-114583, and the ssl eMudhra distrust CVE-2026-115557), and the system Bash was Ubuntu's 5.2.21 while upstream-current Bash is 5.3 at patch level 20.

## Decision

Pin the AEGIS toolchain as recorded in [TOOLCHAIN.md](../TOOLCHAIN.md):

- **Python 3.15.3** — built from the official python.org source tarball, SHA-256 verified, installed under `~/workspace/tools/python-3.15.3/`. The system Python (3.12.3) is never the AEGIS interpreter.
- **Bash 5.3.20** — built from the official GNU bash-5.3 tarball with all 20 official GNU patches applied, installed under `~/workspace/tools/bash-5.3.20/`. The system shell is not replaced; AEGIS scripts run under the pinned build.
- **Git and OpenSSL** — distro-pinned to the Ubuntu 24.04 packages, kept current by Ubuntu security updates.

`scripts/check_toolchain.sh` verifies the Python and Bash pins and fails closed on any mismatch.

## Consequences

- A future security release supersedes a pin: moving a pin requires a new ADR and a changelog increment.
- Fresh environments must install the pinned builds and pass `scripts/check_toolchain.sh` before AEGIS work starts.
- Building from upstream source is the accepted route when prebuilt distributions lag a security release (the standalone builds topped out at 3.15.2 on the day 3.15.3 shipped).
