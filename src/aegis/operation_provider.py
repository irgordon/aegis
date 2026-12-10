"""Operation identity, evidence, and the trusted claim and lookup contract (ADR-0019)."""

import hashlib
import re
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Protocol
from uuid import uuid4

from aegis.api import ToolCallRequest
from aegis.evidence import canonical_json
from aegis.scope import TaskScope


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class OperationIntent:
    operation_id: str
    repository: str
    request_fingerprint: str
    decision_record_id: str
    scope_hash: str

    @staticmethod
    def _scope_hash(scope: TaskScope | None) -> str:
        data = (
            None
            if scope is None
            else {
                "scope_id": scope.scope_id,
                "task_id": scope.task_id,
                "authorization_source": scope.authorization_source,
                "paths": [
                    [entry.path, sorted(p.value for p in entry.permissions)]
                    for entry in sorted(scope.paths, key=lambda entry: entry.path)
                ],
            }
        )
        return _digest(canonical_json(data).encode("utf-8"))

    @staticmethod
    def _id(
        nonce: str, repository: str, fingerprint: str, decision_id: str, scope_hash: str
    ) -> str:
        binding = canonical_json(
            ["aegis:operation:v1", nonce, repository, fingerprint, decision_id, scope_hash]
        )
        return nonce + "." + _digest(binding.encode("utf-8"))

    @classmethod
    def issue(
        cls, repository: str, fingerprint: str, decision_id: str, scope: TaskScope | None
    ) -> str:
        return cls._id(uuid4().hex, repository, fingerprint, decision_id, cls._scope_hash(scope))

    @classmethod
    def bind(
        cls,
        operation_id: str,
        repository: str,
        fingerprint: str,
        decision_id: str,
        scope: TaskScope | None,
    ) -> OperationIntent:
        if not isinstance(operation_id, str):
            raise ValueError("a bound operation ID is required")
        nonce = operation_id.partition(".")[0]
        scope_hash = cls._scope_hash(scope)
        if not re.fullmatch("[0-9a-f]{32}", nonce) or operation_id != cls._id(
            nonce, repository, fingerprint, decision_id, scope_hash
        ):
            raise ValueError(
                "operation ID does not match the repository, request, decision and effective scope"
            )
        return cls(operation_id, repository, fingerprint, decision_id, scope_hash)

    def canonical_bytes(self) -> bytes:
        return canonical_json({"record_kind": "operation_intent", **asdict(self)}).encode("utf-8")

    @property
    def record_id(self) -> str:
        return _digest(self.canonical_bytes())


class Completion(StrEnum):
    COMMITTED = "committed"
    NO_EXECUTION = "no_execution"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class OperationProof:
    operation_id: str
    completion: Completion
    content_hash: str | None = None
    size: int | None = None
    executor_stopped: bool = False
    precondition_holds: bool = False

    def __post_init__(self) -> None:
        if self.completion is Completion.COMMITTED and (
            not isinstance(self.size, int)
            or isinstance(self.size, bool)
            or self.size < 0
            or not isinstance(self.content_hash, str)
            or not re.fullmatch("sha256:[0-9a-f]{64}", self.content_hash)
        ):
            raise ValueError("committed proof requires a content hash and byte size")


class OperationProvider(Protocol):
    """Trusted adapter. Lookup returns authoritative proof for this bound operation."""

    def lookup(self, intent: OperationIntent) -> OperationProof: ...

    def claim(
        self, intent: OperationIntent, *, request: ToolCallRequest, retry: bool
    ) -> AbstractContextManager[bool]:
        """Grant a fresh operation only once. For retry, atomically recheck no effect,
        executor termination and the original write precondition. Keep the claim
        exclusive and the precondition protected until the context exits.
        """
        ...


@dataclass(frozen=True)
class OperationOutcome:
    operation_id: str
    execution_record_id: str

    def canonical_bytes(self) -> bytes:
        return canonical_json({"record_kind": "operation_outcome", **asdict(self)}).encode("utf-8")

    @property
    def record_id(self) -> str:
        return _digest(self.canonical_bytes())
