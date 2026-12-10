"""Repository Mediator: the sole repository-affecting path (ADR-0010 §6).

The mediator executes one request only when an ALLOW decision is bound to
that exact request and to a task scope authorizing the operation. It never
reevaluates policy, acquires approval, changes FSM state, or alters
requested content. Checks run in the normative order of ADR-0010 §6:
binding and authority are verified before any repository access, logical
authorization (task scope) before physical containment (repository root).
Execution results are returned as data; recording them as evidence is a
separate concern, outside this module.
"""

import errno
import hashlib
import os
import stat
from contextlib import ExitStack
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from aegis.api import ToolCallRequest
from aegis.engine import request_fingerprint
from aegis.evidence import build_record
from aegis.operation_provider import OperationIntent
from aegis.policy import DecisionOutcome, PolicyDecision
from aegis.scope import Permission, TaskScope, normalize_repo_path

READ_TOOL = "repo.read_file"
WRITE_TOOL = "repo.write_file"
CREATE_TOOL = "repo.create_file"


class ExecutionStatus(Enum):
    EXECUTED = "executed"
    UNKNOWN = "unknown"
    NO_EXECUTION = "no_execution"
    NOT_ALLOWED = "not_allowed"
    FINGERPRINT_MISMATCH = "fingerprint_mismatch"
    SCOPE_MISSING = "scope_missing"
    SCOPE_MISMATCH = "scope_mismatch"
    PATH_INVALID = "path_invalid"
    PATH_NOT_AUTHORIZED = "path_not_authorized"
    CONTAINMENT_VIOLATION = "containment_violation"
    TARGET_CONFLICT = "target_conflict"
    EXECUTION_FAILURE = "execution_failure"
    UNSUPPORTED_TOOL = "unsupported_tool"
    INVALID_PARAMS = "invalid_params"


@dataclass(frozen=True)
class ExecutionResult:
    status: ExecutionStatus
    tool: str
    path: str | None = None
    detail: str = ""
    content: str | None = None
    content_hash: str | None = None
    size: int | None = None
    decision: PolicyDecision | None = None
    operation_id: str | None = None


class RepositoryMediator:
    """Executes authorized repository file operations beneath one root."""

    def __init__(self, root: Path) -> None:
        self._root = root.absolute()

    @property
    def repository(self) -> str:
        return str(self._root)

    def execute(
        self,
        request: ToolCallRequest,
        decision: PolicyDecision,
        task_scope: TaskScope | None,
        *,
        operation_id: str,
    ) -> ExecutionResult:
        request = replace(request, params=dict(request.params))
        tool = request.tool

        def reject(
            status: ExecutionStatus, detail: str, path: str | None = None
        ) -> ExecutionResult:
            return ExecutionResult(
                status=status,
                tool=tool,
                path=path,
                detail=detail,
                decision=decision,
                operation_id=operation_id,
            )

        if decision.outcome is not DecisionOutcome.ALLOW:
            return reject(
                ExecutionStatus.NOT_ALLOWED,
                f"decision outcome is {decision.outcome.value}, not allow",
            )
        try:
            fingerprint = request_fingerprint(request)
        except ValueError as err:
            return reject(
                ExecutionStatus.FINGERPRINT_MISMATCH, f"request cannot be fingerprinted: {err}"
            )
        if fingerprint != decision.request_fingerprint:
            return reject(
                ExecutionStatus.FINGERPRINT_MISMATCH,
                "the presented request is not the request the decision evaluated",
            )
        OperationIntent.bind(
            operation_id,
            self.repository,
            fingerprint,
            build_record(request, decision).record_id,
            task_scope,
        )
        if task_scope is None or decision.task_scope_id is None:
            return reject(
                ExecutionStatus.SCOPE_MISSING,
                "no task scope is bound to this decision; no paths are authorized",
            )
        if task_scope.scope_id != decision.task_scope_id or task_scope.task_id != request.task_id:
            return reject(
                ExecutionStatus.SCOPE_MISMATCH,
                "the presented task scope is not the scope bound to this decision",
            )
        if tool not in (READ_TOOL, WRITE_TOOL, CREATE_TOOL):
            return reject(
                ExecutionStatus.UNSUPPORTED_TOOL, f"tool {tool!r} is not a repository operation"
            )
        allowed_params = {"path"} if tool == READ_TOOL else {"path", "content"}
        extra = set(request.params) - allowed_params
        raw_path = request.params.get("path")
        if extra or not isinstance(raw_path, str):
            return reject(
                ExecutionStatus.INVALID_PARAMS,
                "parameters do not match the operation schema",
            )
        content: str | None = None
        if tool in (WRITE_TOOL, CREATE_TOOL):
            raw_content = request.params.get("content")
            if not isinstance(raw_content, str):
                return reject(
                    ExecutionStatus.INVALID_PARAMS,
                    "write operations require a string 'content' parameter",
                )
            content = raw_content
        try:
            normalized = normalize_repo_path(raw_path)
        except ValueError as err:
            return reject(ExecutionStatus.PATH_INVALID, str(err))
        granted = task_scope.permissions_for(normalized)
        if granted is None:
            return reject(
                ExecutionStatus.PATH_NOT_AUTHORIZED,
                f"path {normalized!r} is not in the task scope",
                normalized,
            )
        if tool == READ_TOOL:
            eligible = Permission.READ in granted
        elif tool == CREATE_TOOL:
            eligible = Permission.CREATE in granted
        else:
            eligible = bool(granted & {Permission.CREATE, Permission.MODIFY})
        if not eligible:
            return reject(
                ExecutionStatus.PATH_NOT_AUTHORIZED,
                f"task scope does not grant this operation on {normalized!r}",
                normalized,
            )
        try:
            result = self._perform(tool, normalized, granted, content, decision)
            return replace(result, operation_id=operation_id)
        except (OSError, ValueError) as err:
            status = ExecutionStatus.EXECUTION_FAILURE
            if isinstance(err, OSError) and err.errno == errno.ELOOP:
                status = ExecutionStatus.CONTAINMENT_VIOLATION
            elif isinstance(err, (FileExistsError, IsADirectoryError)) or (
                isinstance(err, FileNotFoundError) and tool == READ_TOOL
            ):
                status = ExecutionStatus.TARGET_CONFLICT
            return reject(status, f"{type(err).__name__}: {err}", normalized)

    @staticmethod
    def _required_permission(tool: str, exists: bool) -> Permission:
        if tool == READ_TOOL:
            return Permission.READ
        if tool == CREATE_TOOL:
            return Permission.CREATE
        return Permission.MODIFY if exists else Permission.CREATE

    def _perform(
        self,
        tool: str,
        normalized: str,
        granted: frozenset[Permission],
        content: str | None,
        decision: PolicyDecision,
    ) -> ExecutionResult:
        *directories, name = normalized.split("/")
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        effects_possible = False
        try:
            with ExitStack() as stack:
                parent = os.open(self._root, directory_flags)
                stack.callback(os.close, parent)
                for segment in directories:
                    try:
                        child = os.open(segment, directory_flags, dir_fd=parent)
                    except NotADirectoryError:
                        mode = os.stat(segment, dir_fd=parent, follow_symlinks=False).st_mode
                        if stat.S_ISLNK(mode):
                            raise OSError(errno.ELOOP, "symlink in repository path") from None
                        raise
                    stack.callback(os.close, child)
                    parent = child
                try:
                    leaf_mode: int | None = os.stat(
                        name, dir_fd=parent, follow_symlinks=False
                    ).st_mode
                except FileNotFoundError:
                    leaf_mode = None
                required = self._required_permission(tool, leaf_mode is not None)
                if required not in granted:
                    return ExecutionResult(
                        ExecutionStatus.PATH_NOT_AUTHORIZED,
                        tool,
                        normalized,
                        f"task scope does not grant {required.value} on {normalized!r}",
                        decision=decision,
                    )
                if leaf_mode is not None and stat.S_ISLNK(leaf_mode):
                    raise OSError(errno.ELOOP, "symlink at repository target")
                flags = os.O_RDONLY if required is Permission.READ else os.O_WRONLY
                if required is Permission.CREATE:
                    flags |= os.O_CREAT | os.O_EXCL
                try:
                    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o666, dir_fd=parent)
                except FileNotFoundError:
                    if required is Permission.MODIFY:
                        return ExecutionResult(
                            ExecutionStatus.TARGET_CONFLICT,
                            tool,
                            normalized,
                            "modify target disappeared",
                            decision=decision,
                        )
                    raise
                except FileExistsError, PermissionError, IsADirectoryError:
                    raise
                except OSError:
                    effects_possible = required is Permission.CREATE
                    raise
                effects_possible = required is Permission.CREATE
                stack.callback(os.close, fd)
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    return ExecutionResult(
                        status=ExecutionStatus.TARGET_CONFLICT,
                        tool=tool,
                        path=normalized,
                        detail="expected a regular file",
                        decision=decision,
                    )
                with os.fdopen(fd, "rb" if content is None else "wb", closefd=False) as handle:
                    if content is None:
                        effects_possible = True
                        data = handle.read()
                        content = data.decode("utf-8")
                    else:
                        data = content.encode("utf-8")
                        effects_possible = True
                        if required is Permission.MODIFY:
                            os.ftruncate(fd, 0)
                        handle.write(data)
        except (OSError, ValueError) as err:
            if not effects_possible:
                raise
            return ExecutionResult(
                ExecutionStatus.UNKNOWN,
                tool,
                normalized,
                f"{type(err).__name__}: {err}",
                decision=decision,
            )
        return ExecutionResult(
            status=ExecutionStatus.EXECUTED,
            tool=tool,
            path=normalized,
            content=content if tool == READ_TOOL else None,
            content_hash="sha256:" + hashlib.sha256(data).hexdigest(),
            size=len(data),
            decision=decision,
        )
