# AEGIS Toolchain

The pinned toolchain AEGIS is built and verified against. Recorded by ADR-0001. A tool that does not meet its pin is not used for AEGIS work until the pin is updated by a new ADR.

Checked 2026-12-08.

| Tool | Pin | Source | Notes |
| --- | --- | --- | --- |
| Python | **3.15.3** | Built from the official python.org source tarball (SHA-256 verified against python.org) | Installed at `~/workspace/tools/python-3.15.3/`, linked as `python3.15`. 3.15.3 (2026-12-08) is the current release and carries the security fixes of 3.15.1–3.15.3, including bundled libexpat 2.11.0. pip 26.3. |
| Bash | **5.3, patch level 20** (`5.3.20`) | Built from the official GNU bash-5.3 tarball with all 20 official GNU patches (bash53-001 through bash53-020) | Installed at `~/workspace/tools/bash-5.3.20/`. The system bash (Ubuntu 5.2.21) is not replaced; AEGIS scripts run under the pinned build. |
| Git | 2.43.0 | Ubuntu 24.04 distro package | Distro-pinned: kept current by Ubuntu security updates. |
| OpenSSL | 3.0.13 | Ubuntu 24.04 distro package | Distro-pinned: kept current by Ubuntu security updates. Python 3.15.3 links this build. |

## Rule

- Start from the current release with no known unpatched vulnerabilities. When a security release supersedes a pin, the pin moves — by ADR, with the changelog incremented.
- The system Python (3.12.3) is not the AEGIS interpreter. AEGIS work uses `python3.15` only.
- Verify with `scripts/check_toolchain.sh` before starting work in a fresh environment.
