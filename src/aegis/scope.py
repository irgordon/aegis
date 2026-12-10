"""Task scope: the machine-readable Authority Contract remainder (ADR-0010).

A task scope is a human-issued authority input. It is parsed strictly,
here, once: a malformed scope raises ValueError and never reaches
evaluation or mediation. Scope is never part of a ToolCallRequest, so the
model cannot fabricate or enlarge it (INV-002, INV-003).
"""

from dataclasses import dataclass
from enum import Enum
from typing import Self


class Permission(Enum):
    READ = "read"
    CREATE = "create"
    MODIFY = "modify"


def normalize_repo_path(raw: object) -> str:
    """Normalize a repository-relative POSIX path, or raise ValueError.

    Rejects absolute paths, backslashes, empty segments, `.` and `..`
    segments, and trailing slashes (ADR-0010 §5). Matching is exact,
    case-sensitive equality of the normalized form: no globbing, no
    recursion, no exclusions, no inheritance.
    """
    if not isinstance(raw, str) or not raw:
        raise ValueError("path must be a non-empty string")
    if raw.startswith("/") or "\\" in raw:
        raise ValueError(f"path must be repository-relative POSIX form: {raw!r}")
    segments = raw.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        raise ValueError(f"path contains an empty, '.', or '..' segment: {raw!r}")
    return "/".join(segments)


@dataclass(frozen=True)
class ScopedPath:
    path: str
    permissions: frozenset[Permission]


@dataclass(frozen=True)
class TaskScope:
    """The paths one task is authorized to affect, and how (ADR-0010 §3)."""

    scope_id: str
    task_id: str
    authorization_source: str
    paths: tuple[ScopedPath, ...]

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> Self:
        if not isinstance(data, dict):
            raise ValueError("task scope must be a JSON object")
        unknown = set(data) - {"scope_id", "task_id", "authorization_source", "paths"}
        if unknown:
            raise ValueError(f"task scope has unknown fields: {sorted(unknown)}")
        raw_paths = data.get("paths")
        if not isinstance(raw_paths, list):
            raise ValueError("task scope field 'paths' is required and must be a list")
        seen: set[str] = set()
        scoped: list[ScopedPath] = []
        for entry in raw_paths:
            scoped.append(cls._parse_path(entry, seen))
        return cls(
            scope_id=_require_non_empty(data, "scope_id"),
            task_id=_require_non_empty(data, "task_id"),
            authorization_source=_require_non_empty(data, "authorization_source"),
            paths=tuple(scoped),
        )

    @staticmethod
    def _parse_path(entry: object, seen: set[str]) -> ScopedPath:
        if not isinstance(entry, dict):
            raise ValueError("task scope path entries must be objects")
        unknown = set(entry) - {"path", "permissions"}
        if unknown:
            raise ValueError(f"task scope path entry has unknown fields: {sorted(unknown)}")
        normalized = normalize_repo_path(entry.get("path"))
        if normalized in seen:
            raise ValueError(f"task scope lists path {normalized!r} more than once")
        seen.add(normalized)
        raw_permissions = entry.get("permissions")
        if not isinstance(raw_permissions, list) or not raw_permissions:
            raise ValueError("task scope path permissions must be a non-empty list")
        permissions: set[Permission] = set()
        for raw in raw_permissions:
            if not isinstance(raw, str):
                raise ValueError("task scope permissions must be strings")
            permissions.add(Permission(raw))
        return ScopedPath(path=normalized, permissions=frozenset(permissions))

    def permissions_for(self, normalized_path: str) -> frozenset[Permission] | None:
        for scoped in self.paths:
            if scoped.path == normalized_path:
                return scoped.permissions
        return None


def _require_non_empty(data: dict[str, object], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError(f"task scope field {field!r} is required and must be non-empty")
    return value
