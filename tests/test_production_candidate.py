import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import yaml

import aegis

ROOT = Path(__file__).resolve().parent.parent

ADR_INVENTORY = {
    "0001-toolchain-pins.md": "Accepted",
    "0002-python-stdlib-only.md": "Accepted",
    "0003-fsm-reserved-states.md": "Accepted",
    "0004-policy-decision-core.md": "Accepted",
    "0005-unclassified-sentinels.md": "Accepted",
    "0006-evidence-record-contract.md": "Accepted",
    "0007-evidence-persistence.md": "Accepted",
    "0008-comments-leave-source.md": "Accepted",
    "0009-roadmap-realignment.md": "Accepted",
    "0010-request-binding-and-task-scope.md": "Accepted",
    "0011-execution-boundary.md": "Accepted",
    "0012-execution-evidence.md": "Accepted",
    "0013-human-elevation.md": "Accepted",
    "0014-approval-execution-binding.md": "Accepted",
    "0015-failure-containment.md": "Accepted",
    "0016-immutable-policy-bundles.md": "Accepted",
    "0017-approval-parsing-parity.md": "Accepted",
    "0018-finite-recovery-limits.md": "Accepted",
    "0019-unknown-mediator-completion.md": "Accepted",
    "0020-strict-policy-fields.md": "Accepted",
    "0021-active-bundle-presence.md": "Accepted",
    "0022-raw-request-denials.md": "Accepted",
    "0023-recovery-budget-exhaustion.md": "Accepted",
    "0024-escalation-deadline-format.md": "Accepted",
    "0025-escalation-expiry-determination.md": "Accepted",
    "0026-suspend-expired-escalation.md": "Accepted",
    "0027-human-attention-metrics.md": "Accepted",
    "0028-blank-safer-path-rationale.md": "Accepted",
    "0029-evidence-durability.md": "Accepted",
    "0030-blocked-decision-persistence.md": "Accepted",
    "0031-supported-local-workflow.md": "Accepted",
    "0032-supported-deployment-profile.md": "Accepted",
    "0033-filesystem-exclusive-claim.md": "Accepted",
    "0034-profile-closure-and-production-candidate-gate.md": "Accepted",
    "0035-production-candidate.md": "Accepted",
    "0036-v1-0-0-release.md": "Accepted",
    "0037-ci-build-location.md": "Accepted",
    "0038-ci-step-env.md": "Accepted",
    "0039-publication-durability.md": "Accepted",
    "0040-verified-ci-restore.md": "Accepted",
    "0041-protected-dependency-changes.md": "Accepted",
    "0042-implement-protected-dependency-changes.md": "Accepted",
    "0043-atomic-first-publication.md": "Accepted",
    "0044-release-gate-adr-inventory.md": "Accepted",
    "0045-governance-document-restoration.md": "Accepted",
    "0046-verified-ci-gate-tool-install.md": "Accepted",
    "0047-pin-ci-checkout-action.md": "Proposed",
}

ADR_NON_DECISIONS = {"0000-template.md", "README.md"}

GOVERNANCE_DIGESTS = {
    "AUTHORITY_GOVERNANCE.md": "8b8005dd264d5d93157ba191c0bbe296860c70dffe4672e83e8b2471846729ac",
    "BOUNDARY_GOVERNANCE.md": "226000d1b14bddcca0b1ef2e60d382db46c55f99a17d0e322aa9fba35275fd8d",
    "ESCALATION_GOVERNANCE.md": "7901f9c1570dfb2e002c5407df879b2bdd34dc1ee3471dd6f5ec963235cd5078",
    "FEATURE_GOVERNANCE.md": "9fb1b2a63e8a22dd1104d7cc1ea72b6ef108cf5a44008f22a167d6cd60c8da8b",
}


def leading_status_word(text: str) -> str | None:
    tokens = text.split()
    if not tokens:
        return None
    return tokens[0].rstrip(".,")


def declared_statuses(text: str) -> list[str | None]:
    found: list[str | None] = []
    fence = ""
    awaiting_value = False
    for line in text.splitlines():
        marker = re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip(" \t"):
                fence = ""
            continue
        if marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
            continue
        if not line.strip():
            continue
        if awaiting_value:
            found[-1] = leading_status_word(line)
            awaiting_value = False
        if line.startswith("Status:"):
            found.append(leading_status_word(line.removeprefix("Status:")))
        elif line.rstrip() == "## Status":
            found.append(None)
            awaiting_value = True
    return found


def adr_inventory_failures(adr_dir: Path) -> list[str]:
    failures: list[str] = []
    present = {path.name for path in adr_dir.glob("*.md")} - ADR_NON_DECISIONS
    for name in sorted(set(ADR_INVENTORY) - present):
        failures.append(f"missing ADR file: {name}")
    for name in sorted(present - set(ADR_INVENTORY)):
        failures.append(f"unexpected ADR file: {name}")
    for name, expected in ADR_INVENTORY.items():
        if name not in present:
            continue
        text = (adr_dir / name).read_text(encoding="utf-8")
        number = name.split("-", 1)[0]
        lines = text.splitlines()
        first_line = lines[0] if lines else ""
        if not first_line.startswith(f"# ADR-{number}:"):
            failures.append(f"{name}: heading does not carry ADR-{number}")
        found = declared_statuses(text)
        if len(found) == 0:
            failures.append(f"{name}: no status declaration")
        elif len(found) > 1:
            failures.append(f"{name}: {len(found)} status declarations, expected exactly one")
        elif found[0] != expected:
            failures.append(f"{name}: status is {found[0]!r}, expected {expected!r}")
    return failures


def governance_digest_failures(governance_dir: Path) -> list[str]:
    failures: list[str] = []
    for name, expected in GOVERNANCE_DIGESTS.items():
        path = governance_dir / name
        if not path.is_file():
            failures.append(f"missing governance file: {name}")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            failures.append(f"{name}: sha256 is {actual}, expected {expected}")
    return failures


def checkout_references(workflow_text: str) -> list[str]:
    document = yaml.safe_load(workflow_text)
    references: list[str] = []
    for job in document["jobs"].values():
        for step in job.get("steps", []):
            uses = step.get("uses")
            if isinstance(uses, str) and uses.split("@", 1)[0].lower() == "actions/checkout":
                references.append(uses)
    return references


def test_release_gate() -> None:
    assert aegis.__version__ == "1.1.5"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.1.5"' in pyproject
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "](CHANGELOG.md)" in readme
    assert "](docs/wiki/)" in readme
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [1.1.5]" in changelog
    assert adr_inventory_failures(ROOT / "docs" / "adr") == []
    assert governance_digest_failures(ROOT / "docs" / "governance") == []
    wiki = (ROOT / "docs" / "wiki" / "README.md").read_text(encoding="utf-8")
    assert "AEGIS is at v1.1.5" in wiki
    assert "released" in wiki


def test_release_gate_rejects_an_incomplete_adr_inventory(tmp_path: Path) -> None:
    adr_copy = tmp_path / "adr"
    shutil.copytree(ROOT / "docs" / "adr", adr_copy)
    assert adr_inventory_failures(adr_copy) == []
    (adr_copy / "0039-publication-durability.md").unlink()
    failures = adr_inventory_failures(adr_copy)
    assert any("0039-publication-durability.md" in failure for failure in failures)
    conflicted = adr_copy / "0040-verified-ci-restore.md"
    conflicted.write_text(
        conflicted.read_text(encoding="utf-8") + "\n## Status\n\nProposed\n",
        encoding="utf-8",
    )
    failures = adr_inventory_failures(adr_copy)
    assert any("0040-verified-ci-restore.md" in failure for failure in failures)
    late = adr_copy / "0043-atomic-first-publication.md"
    late_lines = late.read_text(encoding="utf-8").splitlines()
    late.write_text(
        "\n".join([late_lines[0], *[""] * 14, *late_lines[1:]]) + "\n", encoding="utf-8"
    )
    failures = adr_inventory_failures(adr_copy)
    assert not any("0043-atomic-first-publication.md" in failure for failure in failures)
    fenced_copy = tmp_path / "adr-fenced"
    shutil.copytree(ROOT / "docs" / "adr", fenced_copy)
    example = fenced_copy / "0040-verified-ci-restore.md"
    example.write_text(
        example.read_text(encoding="utf-8") + "\n```\nStatus: Proposed\n```\n",
        encoding="utf-8",
    )
    failures = adr_inventory_failures(fenced_copy)
    assert not any("0040-verified-ci-restore.md" in failure for failure in failures)
    example.write_text(
        example.read_text(encoding="utf-8").replace(
            "Status: Accepted", "~~~~text\n~~~\nStatus: Accepted\n~~~~", 1
        ),
        encoding="utf-8",
    )
    failures = adr_inventory_failures(fenced_copy)
    assert "0040-verified-ci-restore.md: no status declaration" in failures
    example.write_text(
        "# ADR-0040: Verified CI restore\n\n## Status\n~~~~\n~~~\nProposed\n~~~~\nAccepted.\n",
        encoding="utf-8",
    )
    assert adr_inventory_failures(fenced_copy) == []


def test_ci_build_location_is_outside_the_checkout() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    script = (ROOT / "scripts" / "restore_toolchain.sh").read_text(encoding="utf-8")
    assert "github.workspace" not in ci
    assert "GITHUB_WORKSPACE" not in ci
    assert "GITHUB_WORKSPACE" not in script
    assert "runner.temp" in ci
    assert "RUNNER_TEMP" in script
    assert "restore_toolchain.sh" in ci
    assert "run: bash scripts/restore_toolchain.sh all" in ci
    assert ci.index("restore_toolchain.sh all") < ci.index("check_toolchain.sh")
    assert "continue-on-error" not in ci
    approved = "actions/checkout@11d5960a326750d5838078e36cf38b85af677262"
    assert checkout_references(ci) == [approved]
    quoted = f'jobs:\n  gate:\n    steps:\n      - uses: "{approved}"\n'
    named = f"jobs:\n  gate:\n    steps:\n      - name: Checkout\n        uses: {approved}\n"
    spaced = f"jobs:\n  gate:\n    steps:\n      -  uses: {approved}\n"
    reusable = (
        "jobs:\n  call:\n    uses: octo-org/octo-repo/.github/workflows/reusable.yml@main\n"
        f"  gate:\n    steps:\n      - uses: {approved}\n"
    )
    for variant in (quoted, named, spaced, reusable):
        assert checkout_references(variant) == [approved]
    floating = "jobs:\n  gate:\n    steps:\n      - uses: actions/checkout@v4\n"
    different = (
        "jobs:\n  gate:\n    steps:\n"
        "      - uses: actions/checkout@0000000000000000000000000000000000000000\n"
    )
    duplicate = (
        f"jobs:\n  gate:\n    steps:\n      - uses: {approved}\n"
        "      - name: Second checkout\n        uses: actions/checkout@v4\n"
    )
    for variant in (floating, different, duplicate):
        assert checkout_references(variant) != [approved]
    assert 'run: |\n          "$RUNNER_TEMP/gate-venv/bin/python" -m ruff check' in ci
    assert "--exclude" not in ci
    steps_at = ci.index("steps:")
    assert "runner.temp" not in ci[:steps_at]
    assert ci.count("runner.temp") == 1


def test_ci_restore_verifies_before_build(tmp_path: Path) -> None:
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    script = scripts_dir / "restore_toolchain.sh"
    script.write_text(
        (ROOT / "scripts" / "restore_toolchain.sh").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    stub_bin = tmp_path / "bin"
    stub_bin.mkdir()
    log = tmp_path / "stub.log"
    curl_stub = (
        "#!/usr/bin/env bash\n"
        'echo "curl" >> "$STUB_LOG"\n'
        'out=""\n'
        'prev=""\n'
        'for arg in "$@"; do\n'
        '  if [ "$prev" = "-o" ]; then out="$arg"; fi\n'
        '  prev="$arg"\n'
        "done\n"
        "printf 'fixture-bytes' > \"$out\"\n"
    )
    (stub_bin / "curl").write_text(curl_stub, encoding="utf-8")
    for name in ("tar", "patch", "make"):
        (stub_bin / name).write_text(
            f'#!/usr/bin/env bash\necho "{name}" >> "$STUB_LOG"\n', encoding="utf-8"
        )
    for name in ("curl", "tar", "patch", "make"):
        (stub_bin / name).chmod(0o755)
    digest = hashlib.sha256(b"fixture-bytes").hexdigest()
    names = ["Python-3.15.3.tgz", "bash-5.3.tar.gz"] + [f"bash53-{i:03d}" for i in range(1, 21)]
    manifest = scripts_dir / "toolchain-checksums.sha256"
    manifest.write_text("".join(f"{digest}  {name}\n" for name in names), encoding="utf-8")
    env = dict(os.environ)
    env["PATH"] = f"{stub_bin}:{env['PATH']}"
    env["RUNNER_TEMP"] = str(tmp_path / "runner")
    env["STUB_LOG"] = str(log)
    fetched = subprocess.run(
        ["bash", str(script), "fetch"], env=env, capture_output=True, text=True
    )
    assert fetched.returncode == 0
    verified = subprocess.run(
        ["bash", str(script), "verify"], env=env, capture_output=True, text=True
    )
    assert verified.returncode == 0
    bad_digest = ("0" if digest[0] != "0" else "1") + digest[1:]
    manifest.write_text(
        "".join(f"{bad_digest if name == 'bash53-020' else digest}  {name}\n" for name in names),
        encoding="utf-8",
    )
    log.write_text("", encoding="utf-8")
    blocked = subprocess.run(["bash", str(script), "all"], env=env, capture_output=True, text=True)
    assert blocked.returncode != 0
    assert "bash53-020: FAILED" in blocked.stdout + blocked.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    assert len(calls) == 22
    assert all(call == "curl" for call in calls)


def test_ci_gate_tool_install_is_locked_and_precedes_the_gates() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "--upgrade pip" not in ci
    assert ci.count("pip install") == 1
    assert ci.count("python3.15") == 1
    venv_at = ci.index("python3.15 -m venv")
    assert '"$RUNNER_TEMP/gate-venv"' in ci
    install_at = ci.index("pip install")
    assert venv_at < install_at
    assert ci.count("gate-venv/bin/python") == 6
    for bare in (
        "python3.15 -m pip",
        "python3.15 -m ruff",
        "python3.15 -m mypy",
        "python3.15 -m pytest",
        "python3.15 scripts/check_no_comments.py",
    ):
        assert bare not in ci
    assert "--require-hashes" in ci
    assert "--only-binary=:all:" in ci
    assert "--no-cache-dir" in ci
    assert "-r scripts/ci-gate-requirements.txt" in ci
    for gate_command in ("-m ruff", "-m mypy", "-m pytest", "check_no_comments.py"):
        assert install_at < ci.index(gate_command)
    lock = (ROOT / "scripts" / "ci-gate-requirements.txt").read_text(encoding="utf-8")
    entries = [line for line in lock.splitlines() if line.strip()]
    assert len(entries) == 13
    pattern = re.compile(r"^[a-z0-9-]+==[0-9.]+ --hash=sha256:[0-9a-f]{64}$")
    for entry in entries:
        assert pattern.match(entry), entry
    for tool in ("pytest==9.2.0", "ruff==0.17.6", "mypy==2.4.1", "pyyaml==6.0.4"):
        assert any(entry.startswith(tool) for entry in entries)


def write_fixture_wheel(directory: Path, module_bytes: bytes) -> Path:
    wheel = directory / "aegis_fixture-0.1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("aegis_fixture/__init__.py", module_bytes)
        archive.writestr(
            "aegis_fixture-0.1.dist-info/METADATA",
            "Metadata-Version: 2.1\nName: aegis-fixture\nVersion: 0.1\n",
        )
        archive.writestr(
            "aegis_fixture-0.1.dist-info/WHEEL",
            "Wheel-Version: 1.0\nGenerator: aegis-tests\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n",
        )
        archive.writestr(
            "aegis_fixture-0.1.dist-info/RECORD",
            "aegis_fixture/__init__.py,,\n"
            "aegis_fixture-0.1.dist-info/METADATA,,\n"
            "aegis_fixture-0.1.dist-info/WHEEL,,\n"
            "aegis_fixture-0.1.dist-info/RECORD,,\n",
        )
    return wheel


def install_fixture(
    tmp_path: Path, requirements: str, target: Path
) -> subprocess.CompletedProcess[str]:
    req = tmp_path / "requirements.txt"
    req.write_text(requirements, encoding="utf-8")
    env = dict(os.environ)
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--require-hashes",
            "--only-binary=:all:",
            "--no-cache-dir",
            "--no-index",
            "--find-links",
            str(tmp_path / "wheels"),
            "--target",
            str(target),
            "-r",
            str(req),
        ],
        env=env,
        capture_output=True,
        text=True,
    )


def test_ci_gate_install_verifies_wheel_bytes(tmp_path: Path) -> None:
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    approved = write_fixture_wheel(wheels, b"VALUE = 'approved'\n")
    digest = hashlib.sha256(approved.read_bytes()).hexdigest()
    pinned = f"aegis-fixture==0.1 --hash=sha256:{digest}\n"
    installed = install_fixture(tmp_path, pinned, tmp_path / "target")
    assert installed.returncode == 0
    assert (tmp_path / "target" / "aegis_fixture" / "__init__.py").is_file()
    write_fixture_wheel(wheels, b"VALUE = 'different'\n")
    rejected = install_fixture(tmp_path, pinned, tmp_path / "tampered")
    assert rejected.returncode != 0
    assert "do not match the hashes" in (rejected.stdout + rejected.stderr).lower()
    unpinned = install_fixture(tmp_path, "aegis-fixture==0.1\n", tmp_path / "hashless")
    assert unpinned.returncode != 0
    assert "hashes are required" in (unpinned.stdout + unpinned.stderr).lower()
