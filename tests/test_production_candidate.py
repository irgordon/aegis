import re
from pathlib import Path

import aegis

ROOT = Path(__file__).resolve().parent.parent


def test_production_candidate_gate() -> None:
    assert aegis.__version__ == "1.0.0-rc1"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.0.0-rc1"' in pyproject
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "v1.0.0-rc1" in readme
    changelog = (ROOT / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [1.0.0-rc1]" in changelog
    adr_dir = ROOT / "docs" / "adr"
    for path in sorted(adr_dir.glob("*.md")):
        match = re.match(r"(\d{4})-", path.name)
        if match is None or not 1 <= int(match.group(1)) <= 34:
            continue
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:15])
        assert "Accepted" in head, path.name
        assert "Proposed" not in head, path.name
    wiki = (ROOT / "docs" / "wiki" / "README.md").read_text(encoding="utf-8")
    assert "Production Candidate" in wiki
    assert "1.0.0-rc1" in wiki
    assert "v1.0.0 is not yet released" in wiki
