"""Reject comments in executable source (ADR-0008).

Scans Python files with the tokenizer, so only real comment tokens are
flagged — strings and docstrings are never mistaken for comments — and
scans shell scripts and TOML files line by line. The only allowlist is
mechanically required syntax: a line-1 shebang and a Python encoding
declaration. Exits 0 when no comments are found, 1 listing each violation.
"""

import re
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENCODING_DECL = re.compile(r"^#.*?coding[:=][ \t]*[-\w.]+")


def python_violations(path: Path) -> list[str]:
    found = []
    with path.open("rb") as handle:
        for token in tokenize.tokenize(handle.readline):
            if token.type != tokenize.COMMENT:
                continue
            line_no, text = token.start[0], token.string
            if line_no == 1 and text.startswith("#!"):
                continue
            if line_no <= 2 and ENCODING_DECL.match(text):
                continue
            found.append(f"{path.relative_to(ROOT)}:{line_no}: {text}")
    return found


def line_violations(path: Path) -> list[str]:
    found = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.lstrip().startswith("#"):
            continue
        if line_no == 1 and line.startswith("#!"):
            continue
        found.append(f"{path.relative_to(ROOT)}:{line_no}: {line.strip()}")
    return found


def main() -> int:
    violations: list[str] = []
    for base in (ROOT / "src", ROOT / "tests", ROOT / "scripts"):
        for path in sorted(base.rglob("*.py")):
            violations.extend(python_violations(path))
        for path in sorted(base.rglob("*.sh")):
            violations.extend(line_violations(path))
    pyproject = ROOT / "pyproject.toml"
    if pyproject.exists():
        violations.extend(line_violations(pyproject))
    if violations:
        print("Comment check FAILED (ADR-0008):")
        for violation in violations:
            print(f"  {violation}")
        return 1
    print("Comment check passed: no comments in executable source.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
