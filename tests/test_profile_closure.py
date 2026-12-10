from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"


def test_profile_closure_documentation_is_present() -> None:
    wiki = (DOCS / "wiki" / "README.md").read_text(encoding="utf-8")
    assert "exclusive" in wiki
    assert "store already in use" in wiki
    assert "no checkpoint backend" in wiki
    assert "no automatic crash reconciliation" in wiki
    assert "no automatic rollback execution" in wiki
    assert "The profile is closed" in wiki
    assert "Production Candidate is gated" in wiki
    adr = (DOCS / "adr" / "0033-filesystem-exclusive-claim.md").read_text(encoding="utf-8")
    assert "INTEGRITY_CONFLICT" in adr
    assert "not committed" in adr
    assert "last good backup" in adr
