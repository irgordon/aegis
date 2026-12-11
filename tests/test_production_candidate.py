import re
from pathlib import Path

import aegis

ROOT = Path(__file__).resolve().parent.parent


def test_release_gate() -> None:
    assert aegis.__version__ == "1.0.2"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.0.2"' in pyproject
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "v1.0.2" in readme
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [1.0.2]" in changelog
    adr_dir = ROOT / "docs" / "adr"
    for path in sorted(adr_dir.glob("*.md")):
        match = re.match(r"(\d{4})-", path.name)
        if match is None or not 1 <= int(match.group(1)) <= 37:
            continue
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:15])
        assert "Accepted" in head, path.name
        assert "Proposed" not in head, path.name
    wiki = (ROOT / "docs" / "wiki" / "README.md").read_text(encoding="utf-8")
    assert "AEGIS is at v1.0.2" in wiki
    assert "released" in wiki


def test_ci_build_location_is_outside_the_checkout() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "github.workspace" not in ci
    assert "GITHUB_WORKSPACE" not in ci
    assert "runner.temp" in ci
    assert "RUNNER_TEMP" in ci
    assert "run: python3.15 -m ruff check" in ci
    assert "--exclude" not in ci
    steps_at = ci.index("steps:")
    assert "runner.temp" not in ci[:steps_at]
    assert ci.count("runner.temp") == 1
