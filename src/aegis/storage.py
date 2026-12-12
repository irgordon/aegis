"""Evidence persistence (ADR-0007).

The EvidenceStore protocol separates the storage interface from concrete
backends. FileSystemEvidenceStore is the stdlib-only local backend:
append-only, idempotent, atomic publication, and identifier verification
before every write and after every read. Outcomes are explicit values;
OS-level failures are captured into STORAGE_FAILURE, never raised.

Persistence mechanics live here, outside aegis.evidence.build_record().
"""

import contextlib
import fcntl
import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self

_ID_PATTERN = re.compile(r"^sha256:([0-9a-f]{64})$")


class StoreStatus(Enum):
    """The explicit outcomes of a storage operation (ADR-0007)."""

    STORED = "stored"
    ALREADY_PRESENT = "already_present"
    NOT_FOUND = "not_found"
    INVALID_RECORD = "invalid_record"
    INTEGRITY_CONFLICT = "integrity_conflict"
    STORAGE_FAILURE = "storage_failure"


@dataclass(frozen=True)
class PutResult:
    status: StoreStatus
    record_id: str
    detail: str = ""


@dataclass(frozen=True)
class GetResult:
    status: StoreStatus
    record_id: str
    data: bytes | None = None
    detail: str = ""


class StoredRecord(Protocol):
    """Any immutable, content-addressed record the store can persist.

    Both evidence families (decision records, ADR-0006; execution
    records, ADR-0012) satisfy this through the same two members, so one
    store serves every family with no family-specific storage path.
    """

    @property
    def record_id(self) -> str: ...

    def canonical_bytes(self) -> bytes: ...


class EvidenceStore(Protocol):
    """What any evidence backend must provide (ADR-0007)."""

    def put(self, record: StoredRecord) -> PutResult: ...

    def get(self, record_id: str) -> GetResult: ...


def _hex_of(record_id: str) -> str | None:
    match = _ID_PATTERN.match(record_id)
    return match.group(1) if match else None


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _sync_directory(directory: Path) -> None:
    dir_fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    except OSError as err:
        raise OSError(f"directory sync failed for {directory}: {err}") from err
    finally:
        os.close(dir_fd)


class FileSystemEvidenceStore:
    """Append-only evidence storage on a local filesystem.

    One writer per store root at a time (ADR-0007). Paths are derived from
    validated identifier hex only; callers never supply a path.
    """

    def __init__(self, root: Path) -> None:
        self._root = root
        self._closed = False
        lock_path = Path(f"{root}.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise ValueError("store already in use") from None
        except OSError:
            os.close(fd)
            raise
        self._lock_fd = fd

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        os.close(self._lock_fd)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def _path_for(self, hex_digest: str) -> Path:
        return self._root / hex_digest[:2] / (hex_digest[2:] + ".json")

    def put(self, record: StoredRecord) -> PutResult:
        if self._closed:
            raise ValueError("store is closed")
        hex_digest = _hex_of(record.record_id)
        if hex_digest is None:
            return PutResult(
                StoreStatus.INVALID_RECORD,
                record.record_id,
                "record_id is not a sha256 identifier",
            )
        data = record.canonical_bytes()
        if _digest(data) != record.record_id:
            return PutResult(
                StoreStatus.INVALID_RECORD,
                record.record_id,
                "record_id does not match the record's canonical bytes",
            )
        path = self._path_for(hex_digest)
        try:
            if path.exists():
                return self._existing_result(path, data, record.record_id)
            if self._publish(path, data):
                return PutResult(StoreStatus.STORED, record.record_id)
            return self._existing_result(path, data, record.record_id)
        except OSError as err:
            return PutResult(
                StoreStatus.STORAGE_FAILURE,
                record.record_id,
                f"{type(err).__name__}: {err}",
            )

    def get(self, record_id: str) -> GetResult:
        if self._closed:
            raise ValueError("store is closed")
        hex_digest = _hex_of(record_id)
        if hex_digest is None:
            return GetResult(StoreStatus.INVALID_RECORD, record_id, None, "malformed identifier")
        path = self._path_for(hex_digest)
        try:
            if not path.exists():
                return GetResult(StoreStatus.NOT_FOUND, record_id)
            data = path.read_bytes()
        except OSError as err:
            return GetResult(
                StoreStatus.STORAGE_FAILURE,
                record_id,
                None,
                f"{type(err).__name__}: {err}",
            )
        if _digest(data) != record_id:
            return GetResult(
                StoreStatus.INTEGRITY_CONFLICT,
                record_id,
                None,
                "stored bytes do not hash to the requested identifier",
            )
        return GetResult(StoreStatus.STORED, record_id, data)

    def _existing_result(self, path: Path, data: bytes, record_id: str) -> PutResult:
        """The result for a record whose final name is already present.

        One path serves a record present before publication and a
        record whose name a concurrent publisher won (ADR-0043).
        Identical bytes are ALREADY_PRESENT once the shard and the
        store root are durably synced; differing bytes are an
        integrity conflict, and the existing file is preserved.
        """
        existing = path.read_bytes()
        if existing == data:
            _sync_directory(path.parent)
            _sync_directory(self._root)
            return PutResult(StoreStatus.ALREADY_PRESENT, record_id)
        return PutResult(
            StoreStatus.INTEGRITY_CONFLICT,
            record_id,
            "existing bytes under this identifier differ; refusing to overwrite",
        )

    def _publish(self, path: Path, data: bytes) -> bool:
        """Publish a new record atomically, or report a lost race (ADR-0043).

        The ADR-0039 order holds: sync the store root, write and
        fsync the temporary file in the shard, then link it to the
        final name. The link is the atomic step — it creates the
        name or fails with FileExistsError, so exactly one caller
        can win the link for a new record, however many call
        concurrently on this store instance, and at most one caller
        receives STORED: if the winner's cleanup or shard sync
        fails, that caller receives STORAGE_FAILURE and zero
        callers receive STORED. Removing the temporary name is a
        required step, not housekeeping: its failure propagates on
        the published and lost-race paths alike. Only when
        publication itself has already failed is cleanup
        best-effort, so the original diagnostic is preserved. There
        is no fallback to os.replace: a name that already exists is
        never overwritten by publication.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        _sync_directory(self._root)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        published = False
        try:
            with os.fdopen(fd, "wb") as tmp:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            try:
                os.link(tmp_name, path)
                published = True
            except FileExistsError:
                pass
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise
        os.unlink(tmp_name)
        if not published:
            return False
        _sync_directory(path.parent)
        return True
