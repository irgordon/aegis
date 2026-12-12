"""Protected-change detection (ADR-0041, ADR-0042).

Pure and deterministic: the detector compares the checked bytes of a
target with the proposed bytes under one configured protected action
and classifies the change as ordinary, protected, or indeterminate.
It performs no I/O, keeps no state, and judges nothing about whether
a change is desirable; it only establishes which changes are the
protected kind. Anything it cannot establish is indeterminate, and
indeterminate fails closed at every consumer.
"""

import hashlib
import tomllib
from dataclasses import FrozenInstanceError, dataclass
from enum import StrEnum

DEPENDENCIES_FIELD = "[project].dependencies"


class ProtectedVerdict(StrEnum):
    ORDINARY = "ordinary"
    PROTECTED = "protected"
    INDETERMINATE = "indeterminate"


@dataclass(frozen=True, slots=True, init=False)
class ProtectedAction:
    """One configured protected action: a path, a field, a rule identity."""

    path: str
    field: str
    rule_id: str

    def __init__(self, path: str, field: str, rule_id: str) -> None:
        if hasattr(self, "path"):
            raise FrozenInstanceError("cannot reinitialize a protected action")
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "field", field)
        object.__setattr__(self, "rule_id", rule_id)

    def __setstate__(self, state: tuple[str, str, str]) -> None:
        ProtectedAction.__init__(self, *state)


@dataclass(frozen=True)
class ProtectedAssessment:
    """The detector's verdict on one proposed write, with its digests.

    `checked_identity` is the target's filesystem identity captured at
    inspection (device and inode), carried in-process so the mediator
    can detect a same-content replacement; it is never recorded in
    evidence. `added` and `removed` are the dependency delta of a
    protected verdict. `reason` explains an indeterminate verdict.
    """

    rule_id: str
    path: str
    field: str
    verdict: ProtectedVerdict
    checked_digest: str | None
    proposed_digest: str | None
    approval_id: str | None = None
    checked_identity: tuple[int, int] | None = None
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    reason: str | None = None


def digest_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _dependency_set(data: bytes) -> tuple[frozenset[str] | None, str | None]:
    try:
        parsed = tomllib.loads(data.decode("utf-8"))
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return None, "the manifest cannot be parsed as TOML"
    project = parsed.get("project")
    if project is None:
        return frozenset(), None
    if not isinstance(project, dict):
        return None, "the [project] table is malformed"
    dynamic = project.get("dynamic")
    if dynamic is not None:
        if not isinstance(dynamic, list) or not all(isinstance(item, str) for item in dynamic):
            return None, "the [project].dynamic declaration is malformed"
        if "dependencies" in dynamic:
            return None, (
                "dependencies are declared dynamic; the dependency set "
                "cannot be established statically"
            )
    dependencies = project.get("dependencies")
    if dependencies is None:
        return frozenset(), None
    if not isinstance(dependencies, list):
        return None, "the dependencies value is not a static list of strings"
    if not all(isinstance(item, str) for item in dependencies):
        return None, "the dependencies value is not a static list of strings"
    return frozenset(dependencies), None


def detect(
    checked: bytes | None, proposed: bytes | None, action: ProtectedAction
) -> ProtectedAssessment:
    """Classify one proposed write under one protected action.

    Missing bytes on either side, an unsupported field, or an
    unparsable or dynamically declared manifest is indeterminate;
    only a parsed dependency set comparison can produce ordinary or
    protected.
    """
    checked_digest = digest_bytes(checked) if checked is not None else None
    proposed_digest = digest_bytes(proposed) if proposed is not None else None
    verdict = ProtectedVerdict.INDETERMINATE
    reason: str | None = None
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    if checked is None:
        reason = "the checked file is missing or unreadable"
    elif proposed is None:
        reason = "the proposed bytes are missing"
    elif action.field != DEPENDENCIES_FIELD:
        reason = f"unsupported protected field {action.field!r}"
    else:
        checked_set, checked_reason = _dependency_set(checked)
        proposed_set, proposed_reason = _dependency_set(proposed)
        if checked_set is None:
            reason = f"checked manifest: {checked_reason}"
        elif proposed_set is None:
            reason = f"proposed manifest: {proposed_reason}"
        elif checked_set == proposed_set:
            verdict = ProtectedVerdict.ORDINARY
        else:
            verdict = ProtectedVerdict.PROTECTED
            added = tuple(sorted(proposed_set - checked_set))
            removed = tuple(sorted(checked_set - proposed_set))
    return ProtectedAssessment(
        rule_id=action.rule_id,
        path=action.path,
        field=action.field,
        verdict=verdict,
        checked_digest=checked_digest,
        proposed_digest=proposed_digest,
        added=added,
        removed=removed,
        reason=reason,
    )
