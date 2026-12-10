import pytest

from aegis.scope import Permission, TaskScope, normalize_repo_path


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("a.txt", "a.txt"),
        ("docs/a.txt", "docs/a.txt"),
        ("a/b/c-d_e.txt", "a/b/c-d_e.txt"),
    ],
)
def test_normalize_accepts_relative_posix_paths(raw: str, expected: str) -> None:
    assert normalize_repo_path(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "/abs.txt",
        "a\\b.txt",
        "a//b.txt",
        "a/./b.txt",
        "a/../b.txt",
        "../escape.txt",
        "a/b/",
        ".",
        "..",
        42,
        None,
    ],
)
def test_normalize_rejects_nonconforming_paths(raw: object) -> None:
    with pytest.raises(ValueError):
        normalize_repo_path(raw)


def scope_dict(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "scope_id": "scope-1",
        "task_id": "task-1",
        "authorization_source": "ian",
        "paths": [
            {"path": "docs/a.txt", "permissions": ["read", "create"]},
            {"path": "src/b.py", "permissions": ["modify"]},
        ],
    }
    base.update(overrides)
    return base


def test_scope_parses_and_answers_permissions() -> None:
    scope = TaskScope.from_dict(scope_dict())
    assert scope.permissions_for("docs/a.txt") == frozenset({Permission.READ, Permission.CREATE})
    assert scope.permissions_for("src/b.py") == frozenset({Permission.MODIFY})
    assert scope.permissions_for("elsewhere.txt") is None


def test_empty_path_list_authorizes_nothing() -> None:
    scope = TaskScope.from_dict(scope_dict(paths=[]))
    assert scope.permissions_for("docs/a.txt") is None


@pytest.mark.parametrize(
    "broken",
    [
        scope_dict(scope_id=""),
        scope_dict(task_id=""),
        scope_dict(authorization_source=""),
        scope_dict(paths="not-a-list"),
        scope_dict(paths=[{"path": "x.txt", "permissions": []}]),
        scope_dict(paths=[{"path": "x.txt", "permissions": ["execute"]}]),
        scope_dict(paths=[{"path": "x.txt", "permissions": ["read", 3]}]),
        scope_dict(paths=[{"path": "/abs.txt", "permissions": ["read"]}]),
        scope_dict(paths=[{"permissions": ["read"]}]),
        scope_dict(
            paths=[
                {"path": "x.txt", "permissions": ["read"]},
                {"path": "x.txt", "permissions": ["modify"]},
            ]
        ),
        scope_dict(extra_field=True),
        scope_dict(paths=[{"path": "x.txt", "permissions": ["read"], "extra": 1}]),
    ],
)
def test_malformed_scopes_fail_closed(broken: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        TaskScope.from_dict(broken)
