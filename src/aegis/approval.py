"""Human approval: artifact, validation, and approval evidence (ADR-0013).

Approval is external authority. This module parses artifacts strictly,
validates them against every binding — fingerprint, escalation, task
scope, authorization source, disposition, lifetime, revocation — and
produces a structured validation result. Only a VALID result is an
approval fact; every other outcome defaults to no approval. Validation
receives its evaluation time explicitly: nothing here reads a clock,
and nothing here establishes that the named approver issued the
artifact — no signature scheme exists in this release, so a content
structure alone is not authenticity.
"""

import hashlib
from dataclasses import MISSING, dataclass, fields
from datetime import UTC, datetime
from enum import StrEnum

from aegis.api import ToolCallRequest
from aegis.boundary_detector import ProtectedVerdict
from aegis.engine import PolicyBundle
from aegis.escalation import AssembledEscalation, build_escalation
from aegis.evidence import canonical_json
from aegis.policy import PolicyDecision
from aegis.scope import Permission, ScopedPath, TaskScope, normalize_repo_path
from aegis.storage import EvidenceStore, PutResult

SCHEMA_VERSION = "2"
RECORD_KIND = "approval"
_DISPOSITIONS = ("approved", "denied")


def _decode_wire_time(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError(field + " must be an ISO-8601 UTC timestamp string")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(field + " is not a valid ISO-8601 timestamp") from exc


def _as_utc(value: object, field: str) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError(field + " must be an aware datetime")
    try:
        if value.utcoffset() is None:
            raise ValueError(field + " must carry a UTC offset")
        return value.astimezone(UTC)
    except (OverflowError, TypeError) as exc:
        raise ValueError(field + " cannot be converted to UTC") from exc


def _format_utc(value: datetime) -> str:
    return (
        _as_utc(value, "timestamp").isoformat(timespec="microseconds").removesuffix("+00:00") + "Z"
    )


@dataclass(frozen=True)
class ApprovalScope:
    task_scope_id: str | None
    paths: tuple[ScopedPath, ...]

    @classmethod
    def from_dict(cls, data: object) -> ApprovalScope:
        if not isinstance(data, dict):
            raise ValueError("approval_scope must be an object")
        unknown = set(data) - {"task_scope_id", "paths"}
        if unknown:
            raise ValueError("approval_scope has unknown fields")
        scope_id = data.get("task_scope_id")
        raw_paths = data.get("paths")
        if not isinstance(raw_paths, list):
            raise ValueError("approval_scope.paths must be an array")
        paths: list[ScopedPath] = []
        for entry in raw_paths:
            if not isinstance(entry, dict) or set(entry) != {"path", "permissions"}:
                raise ValueError("each approval path entry must have exactly path and permissions")
            raw_permissions = entry["permissions"]
            if not isinstance(raw_permissions, list):
                raise ValueError("permissions must be a non-empty array")
            permissions: set[Permission] = set()
            for raw in raw_permissions:
                if not isinstance(raw, str):
                    raise ValueError("permissions must be strings")
                try:
                    permissions.add(Permission(raw))
                except ValueError as exc:
                    raise ValueError("unknown permission: " + raw) from exc
            if len(permissions) != len(raw_permissions):
                raise ValueError("permissions must not repeat")
            paths.append(ScopedPath(path=entry["path"], permissions=frozenset(permissions)))
        scope = cls(task_scope_id=scope_id, paths=tuple(paths))
        scope._validate()
        return scope

    def _validate(self) -> None:
        if not hasattr(self, "task_scope_id") or (
            self.task_scope_id is not None
            and (not isinstance(self.task_scope_id, str) or not self.task_scope_id)
        ):
            raise ValueError("approval_scope.task_scope_id must be a non-empty string or null")
        if not isinstance(getattr(self, "paths", None), tuple):
            raise ValueError("approval_scope.paths must be a tuple of scoped paths")
        seen: set[str] = set()
        for entry in self.paths:
            if not isinstance(entry, ScopedPath):
                raise ValueError("approval scope requires ScopedPath entries")
            path = normalize_repo_path(getattr(entry, "path", None))
            if path in seen:
                raise ValueError("approval scope paths must not repeat: " + path)
            seen.add(path)
            permissions = getattr(entry, "permissions", None)
            if (
                not isinstance(permissions, frozenset)
                or not permissions
                or not all(isinstance(permission, Permission) for permission in permissions)
            ):
                raise ValueError("approval scope requires a non-empty frozenset of permissions")

    def to_dict(self) -> dict[str, object]:
        return {
            "task_scope_id": self.task_scope_id,
            "paths": [
                {
                    "path": entry.path,
                    "permissions": sorted(p.value for p in entry.permissions),
                }
                for entry in self.paths
            ],
        }


_PROTECTED_BINDING_FIELDS = (
    "protected_rule_id",
    "protected_path",
    "protected_checked_digest",
    "protected_proposed_digest",
)


@dataclass(frozen=True)
class ApprovalArtifact:
    approval_id: str
    request_fingerprint: str
    escalation_id: str
    approver_identity: str
    authorization_source: str
    disposition: str
    approval_scope: ApprovalScope
    issued_at: datetime
    expires_at: datetime | None
    protected_rule_id: str | None = None
    protected_path: str | None = None
    protected_checked_digest: str | None = None
    protected_proposed_digest: str | None = None

    def __post_init__(self) -> None:
        for name in (
            "approval_id",
            "request_fingerprint",
            "escalation_id",
            "approver_identity",
            "authorization_source",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(name + " must be a non-empty string")
        binding = [getattr(self, name) for name in _PROTECTED_BINDING_FIELDS]
        if any(value is not None for value in binding) and not all(
            isinstance(value, str) and value for value in binding
        ):
            raise ValueError("a protected binding must carry rule identity, path, and both digests")
        if not isinstance(self.disposition, str) or self.disposition not in _DISPOSITIONS:
            raise ValueError("disposition must be approved or denied")
        if not isinstance(self.approval_scope, ApprovalScope):
            raise ValueError("approval_scope must be an ApprovalScope")
        self.approval_scope._validate()
        object.__setattr__(self, "issued_at", _as_utc(self.issued_at, "issued_at"))
        if self.expires_at is not None:
            object.__setattr__(self, "expires_at", _as_utc(self.expires_at, "expires_at"))

    @classmethod
    def _from_state(cls, data: object, *, wire: bool) -> ApprovalArtifact:
        if not isinstance(data, dict):
            raise ValueError("approval artifact must have exactly the approval fields")
        all_fields = {field.name for field in fields(cls)}
        required = {
            field.name
            for field in fields(cls)
            if field.default is MISSING and field.default_factory is MISSING
        }
        keys = set(data)
        if not required <= keys <= all_fields:
            raise ValueError("approval artifact must have exactly the approval fields")
        values = dict(data)
        for name in all_fields - keys:
            values[name] = None
        if wire:
            values["approval_scope"] = ApprovalScope.from_dict(values["approval_scope"])
        for name in ("issued_at", "expires_at"):
            value = values[name]
            if name == "expires_at" and value is None:
                continue
            if wire or isinstance(value, str):
                values[name] = _decode_wire_time(value, name)
        return cls(**values)

    @classmethod
    def from_dict(cls, data: object) -> ApprovalArtifact:
        return cls._from_state(data, wire=True)

    @classmethod
    def for_validation(cls, data: object) -> ApprovalArtifact:
        if isinstance(data, ApprovalArtifact):
            return cls._from_state(vars(data), wire=False)
        return cls.from_dict(data)

    def __setstate__(self, state: object) -> None:
        if vars(self):
            raise ValueError("cannot restore over an initialized approval artifact")
        validated = self._from_state(state, wire=False)
        vars(self).update(vars(validated))


class ApprovalStatus(StrEnum):
    VALID = "valid"
    MISSING = "missing"
    MALFORMED = "malformed"
    DENIED_DISPOSITION = "denied_disposition"
    EXPIRED = "expired"
    NOT_YET_VALID = "not_yet_valid"
    REVOKED = "revoked"
    FINGERPRINT_MISMATCH = "fingerprint_mismatch"
    ESCALATION_MISMATCH = "escalation_mismatch"
    SCOPE_MISMATCH = "scope_mismatch"
    SCOPE_EXCEEDS_TASK_SCOPE = "scope_exceeds_task_scope"
    UNAUTHORIZED_SOURCE = "unauthorized_source"
    PROTECTED_MISMATCH = "protected_mismatch"


@dataclass(frozen=True)
class ApprovalValidation:
    status: ApprovalStatus
    approval_id: str | None

    @property
    def is_fact(self) -> bool:
        return self.status is ApprovalStatus.VALID


def validate_approval(
    data: object,
    *,
    request: ToolCallRequest,
    decision: PolicyDecision,
    bundle: PolicyBundle,
    escalation: AssembledEscalation,
    task_scope: TaskScope | None,
    evaluation_time: datetime,
    revoked_approval_ids: frozenset[str] = frozenset(),
) -> ApprovalValidation:
    """Validate an artifact against every binding, or report why not.

    The result is the only route by which approval becomes a fact: only
    VALID carries that meaning. All failures are structured statuses,
    never exceptions and never diagnostic text.
    """
    if data is None:
        return ApprovalValidation(ApprovalStatus.MISSING, None)
    try:
        artifact = ApprovalArtifact.for_validation(data)
    except TypeError, ValueError:
        return ApprovalValidation(ApprovalStatus.MALFORMED, None)
    approval_id = artifact.approval_id
    try:
        moment = _as_utc(evaluation_time, "evaluation_time")
    except TypeError, ValueError:
        return ApprovalValidation(ApprovalStatus.MALFORMED, approval_id)
    if approval_id in revoked_approval_ids:
        return ApprovalValidation(ApprovalStatus.REVOKED, approval_id)
    if artifact.disposition != "approved":
        return ApprovalValidation(ApprovalStatus.DENIED_DISPOSITION, approval_id)
    if moment < artifact.issued_at:
        return ApprovalValidation(ApprovalStatus.NOT_YET_VALID, approval_id)
    if artifact.expires_at is not None and moment > artifact.expires_at:
        return ApprovalValidation(ApprovalStatus.EXPIRED, approval_id)
    if artifact.request_fingerprint != decision.request_fingerprint:
        return ApprovalValidation(ApprovalStatus.FINGERPRINT_MISMATCH, approval_id)
    protected = decision.protected
    if (
        protected is not None
        and protected.verdict is ProtectedVerdict.PROTECTED
        and (
            artifact.protected_rule_id != protected.rule_id
            or artifact.protected_path != protected.path
            or artifact.protected_checked_digest != protected.checked_digest
            or artifact.protected_proposed_digest != protected.proposed_digest
        )
    ):
        return ApprovalValidation(ApprovalStatus.PROTECTED_MISMATCH, approval_id)
    try:
        current = build_escalation(
            request, decision, bundle, deadline=escalation.escalation.deadline
        )
    except ValueError:
        return ApprovalValidation(ApprovalStatus.ESCALATION_MISMATCH, approval_id)
    if escalation != current or artifact.escalation_id != current.escalation_id:
        return ApprovalValidation(ApprovalStatus.ESCALATION_MISMATCH, approval_id)
    if artifact.approval_scope.task_scope_id != decision.task_scope_id:
        return ApprovalValidation(ApprovalStatus.SCOPE_MISMATCH, approval_id)
    if decision.task_scope_id is not None and (
        task_scope is None or task_scope.scope_id != decision.task_scope_id
    ):
        return ApprovalValidation(ApprovalStatus.SCOPE_MISMATCH, approval_id)
    if task_scope is not None and artifact.authorization_source != task_scope.authorization_source:
        return ApprovalValidation(ApprovalStatus.UNAUTHORIZED_SOURCE, approval_id)
    granted = {entry.path: entry.permissions for entry in task_scope.paths} if task_scope else {}
    for entry in artifact.approval_scope.paths:
        allowed = granted.get(entry.path)
        if allowed is None or not entry.permissions <= allowed:
            return ApprovalValidation(ApprovalStatus.SCOPE_EXCEEDS_TASK_SCOPE, approval_id)
    return ApprovalValidation(ApprovalStatus.VALID, approval_id)


def narrowed_scope(task_scope: TaskScope, artifact: ApprovalArtifact) -> TaskScope:
    """The task scope narrowed to what the approval actually approved."""
    granted = {entry.path: entry.permissions for entry in task_scope.paths}
    paths: list[ScopedPath] = []
    for entry in artifact.approval_scope.paths:
        allowed = granted.get(entry.path)
        if allowed is None:
            continue
        intersection = entry.permissions & allowed
        if intersection:
            paths.append(ScopedPath(path=entry.path, permissions=frozenset(intersection)))
    return TaskScope(
        scope_id=task_scope.scope_id,
        task_id=task_scope.task_id,
        authorization_source=task_scope.authorization_source,
        paths=tuple(paths),
    )


@dataclass(frozen=True)
class ApprovalRecord:
    record_id: str
    schema_version: str
    record_kind: str
    approval_id: str
    request_fingerprint: str
    escalation_id: str
    approver_identity: str
    authorization_source: str
    disposition: str
    approval_scope: dict[str, object]
    issued_at: str
    expires_at: str | None
    task_scope_id: str | None
    validation_status: str
    evaluation_time: str
    reevaluation_outcome: str | None
    protected_rule_id: str | None = None
    protected_path: str | None = None
    protected_checked_digest: str | None = None
    protected_proposed_digest: str | None = None

    def content(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "record_kind": self.record_kind,
            "approval_id": self.approval_id,
            "request_fingerprint": self.request_fingerprint,
            "escalation_id": self.escalation_id,
            "approver_identity": self.approver_identity,
            "authorization_source": self.authorization_source,
            "disposition": self.disposition,
            "approval_scope": self.approval_scope,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "task_scope_id": self.task_scope_id,
            "validation_status": self.validation_status,
            "evaluation_time": self.evaluation_time,
            "reevaluation_outcome": self.reevaluation_outcome,
            **(
                {
                    "protected_rule_id": self.protected_rule_id,
                    "protected_path": self.protected_path,
                    "protected_checked_digest": self.protected_checked_digest,
                    "protected_proposed_digest": self.protected_proposed_digest,
                }
                if self.protected_rule_id is not None
                else {}
            ),
        }

    def canonical_bytes(self) -> bytes:
        return canonical_json(self.content()).encode("utf-8")


def build_approval_record(
    artifact: ApprovalArtifact,
    validation: ApprovalValidation,
    *,
    decision: PolicyDecision,
    evaluation_time: datetime,
    reevaluation_outcome: str | None = None,
) -> ApprovalRecord:
    """Bind one artifact and its validation outcome into an immutable record."""

    artifact = ApprovalArtifact.for_validation(artifact)

    def make(record_id: str) -> ApprovalRecord:
        return ApprovalRecord(
            record_id=record_id,
            schema_version=SCHEMA_VERSION,
            record_kind=RECORD_KIND,
            approval_id=artifact.approval_id,
            request_fingerprint=artifact.request_fingerprint,
            escalation_id=artifact.escalation_id,
            approver_identity=artifact.approver_identity,
            authorization_source=artifact.authorization_source,
            disposition=artifact.disposition,
            approval_scope=artifact.approval_scope.to_dict(),
            issued_at=_format_utc(artifact.issued_at),
            expires_at=_format_utc(artifact.expires_at)
            if artifact.expires_at is not None
            else None,
            task_scope_id=decision.task_scope_id,
            validation_status=validation.status.value,
            evaluation_time=_format_utc(evaluation_time),
            reevaluation_outcome=reevaluation_outcome,
            protected_rule_id=artifact.protected_rule_id,
            protected_path=artifact.protected_path,
            protected_checked_digest=artifact.protected_checked_digest,
            protected_proposed_digest=artifact.protected_proposed_digest,
        )

    probe = make("")
    record_id = "sha256:" + hashlib.sha256(probe.canonical_bytes()).hexdigest()
    return make(record_id)


@dataclass(frozen=True)
class ApprovalPersistence:
    record: ApprovalRecord
    put: PutResult


def record_approval(
    store: EvidenceStore,
    artifact: ApprovalArtifact,
    validation: ApprovalValidation,
    *,
    decision: PolicyDecision,
    evaluation_time: datetime,
    reevaluation_outcome: str | None = None,
) -> ApprovalPersistence:
    """Construct the approval record and persist it through the store."""
    record = build_approval_record(
        artifact,
        validation,
        decision=decision,
        evaluation_time=evaluation_time,
        reevaluation_outcome=reevaluation_outcome,
    )
    return ApprovalPersistence(record=record, put=store.put(record))
