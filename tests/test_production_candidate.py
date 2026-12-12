import hashlib
import os
import re
import subprocess
from pathlib import Path

import aegis

ROOT = Path(__file__).resolve().parent.parent


def test_release_gate() -> None:
    assert aegis.__version__ == "1.1.0"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.1.0"' in pyproject
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "v1.1.0" in readme
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [1.1.0]" in changelog
    adr_dir = ROOT / "docs" / "adr"
    for path in sorted(adr_dir.glob("*.md")):
        match = re.match(r"(\d{4})-", path.name)
        if match is None or not 1 <= int(match.group(1)) <= 40:
            continue
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:15])
        assert "Accepted" in head, path.name
        assert "Proposed" not in head, path.name
    wiki = (ROOT / "docs" / "wiki" / "README.md").read_text(encoding="utf-8")
    assert "AEGIS is at v1.1.0" in wiki
    assert "released" in wiki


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
    assert "run: python3.15 -m ruff check" in ci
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
