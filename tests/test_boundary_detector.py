import hashlib

from aegis.boundary_detector import (
    ProtectedAction,
    ProtectedVerdict,
    detect,
    digest_bytes,
)

ACTION = ProtectedAction(
    path="pyproject.toml",
    field="[project].dependencies",
    rule_id="protected-dependency-change",
)

CHECKED = (
    b'[project]\nname = "aegis"\ndescription = "old"\n'
    b'dependencies = ["requests>=2.0", "ruff==0.17.6"]\n'
)


def verdict(checked: bytes | None, proposed: bytes | None) -> ProtectedVerdict:
    return detect(checked, proposed, ACTION).verdict


def test_description_only_edit_is_ordinary() -> None:
    proposed = CHECKED.replace(b'description = "old"', b'description = "new"')
    assert verdict(CHECKED, proposed) is ProtectedVerdict.ORDINARY


def test_added_dependency_is_protected() -> None:
    proposed = CHECKED.replace(b'"ruff==0.17.6"]', b'"ruff==0.17.6", "mypy==2.4.1"]')
    assert verdict(CHECKED, proposed) is ProtectedVerdict.PROTECTED


def test_removed_dependency_is_protected() -> None:
    proposed = CHECKED.replace(b', "ruff==0.17.6"', b"")
    assert verdict(CHECKED, proposed) is ProtectedVerdict.PROTECTED


def test_replaced_dependency_spec_is_protected() -> None:
    proposed = CHECKED.replace(b"requests>=2.0", b"requests>=3.0")
    assert verdict(CHECKED, proposed) is ProtectedVerdict.PROTECTED


def test_reordering_alone_is_ordinary() -> None:
    proposed = CHECKED.replace(
        b'["requests>=2.0", "ruff==0.17.6"]', b'["ruff==0.17.6", "requests>=2.0"]'
    )
    assert verdict(CHECKED, proposed) is ProtectedVerdict.ORDINARY


def test_comments_and_formatting_only_is_ordinary() -> None:
    proposed = (
        b'# a comment\n[project]\nname = "aegis"\ndescription = "old"\n'
        b'dependencies = [\n    "requests>=2.0",\n    "ruff==0.17.6",\n]\n'
    )
    assert verdict(CHECKED, proposed) is ProtectedVerdict.ORDINARY


def test_malformed_checked_toml_is_indeterminate() -> None:
    assert verdict(b"[project\n", CHECKED) is ProtectedVerdict.INDETERMINATE


def test_malformed_proposed_toml_is_indeterminate() -> None:
    assert verdict(CHECKED, b"dependencies = [") is ProtectedVerdict.INDETERMINATE


def test_missing_file_is_indeterminate() -> None:
    assert verdict(None, CHECKED) is ProtectedVerdict.INDETERMINATE


def test_empty_to_non_empty_dependencies_is_protected() -> None:
    checked = b'[project]\nname = "aegis"\n'
    proposed = b'[project]\nname = "aegis"\ndependencies = ["requests>=2.0"]\n'
    assert verdict(checked, proposed) is ProtectedVerdict.PROTECTED


def test_non_empty_to_empty_dependencies_is_protected() -> None:
    proposed = b'[project]\nname = "aegis"\ndescription = "old"\n'
    assert verdict(CHECKED, proposed) is ProtectedVerdict.PROTECTED


def test_no_dependencies_on_either_side_is_ordinary() -> None:
    checked = b'[project]\nname = "aegis"\ndescription = "old"\n'
    proposed = b'[project]\nname = "aegis"\ndescription = "new"\n'
    assert verdict(checked, proposed) is ProtectedVerdict.ORDINARY


def test_dynamic_dependencies_on_checked_side_is_indeterminate() -> None:
    checked = b'[project]\nname = "aegis"\ndynamic = ["dependencies"]\n'
    assessment = detect(checked, CHECKED, ACTION)
    assert assessment.verdict is ProtectedVerdict.INDETERMINATE
    assert assessment.reason is not None
    assert "dynamic" in assessment.reason


def test_dynamic_dependencies_on_proposed_side_is_indeterminate() -> None:
    proposed = b'[project]\nname = "aegis"\ndynamic = ["dependencies"]\n'
    assert verdict(CHECKED, proposed) is ProtectedVerdict.INDETERMINATE


def test_dynamic_other_fields_with_static_dependencies_compares_normally() -> None:
    checked = (
        b'[project]\nname = "aegis"\ndynamic = ["version"]\ndependencies = ["requests>=2.0"]\n'
    )
    proposed = checked.replace(b"requests>=2.0", b"requests>=3.0")
    assert verdict(checked, proposed) is ProtectedVerdict.PROTECTED
    assert verdict(checked, checked) is ProtectedVerdict.ORDINARY


def test_protected_assessment_records_the_delta() -> None:
    proposed = CHECKED.replace(b'"requests>=2.0", "ruff==0.17.6"', b'"requests>=3.0"')
    assessment = detect(CHECKED, proposed, ACTION)
    assert assessment.verdict is ProtectedVerdict.PROTECTED
    assert assessment.added == ("requests>=3.0",)
    assert assessment.removed == ("requests>=2.0", "ruff==0.17.6")


def test_assessment_records_both_digests() -> None:
    proposed = CHECKED.replace(b"requests>=2.0", b"requests>=3.0")
    assessment = detect(CHECKED, proposed, ACTION)
    assert assessment.rule_id == "protected-dependency-change"
    assert assessment.path == "pyproject.toml"
    assert assessment.checked_digest == "sha256:" + hashlib.sha256(CHECKED).hexdigest()
    assert assessment.proposed_digest == digest_bytes(proposed)
    assert assessment.approval_id is None
