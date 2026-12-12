import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

import pytest

from aegis import storage
from aegis.api import ToolCallRequest
from aegis.engine import PolicyBundle, evaluate
from aegis.evidence import EvidenceRecord, build_record
from aegis.storage import FileSystemEvidenceStore, StoreStatus

BUNDLE_DICT: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [
        {"tool": "metrics.read", "capability_class": "L0", "authority_tier": "T0"},
    ],
    "recovery_budget": {
        "max_cumulative_cost": 10.0,
        "max_elapsed_seconds": 300.0,
        "max_attempts_per_error_signature": 3,
        "required_meaningful_progress": "state or evidence must change",
        "state_integrity_requirement": "completion status must be known",
        "duplicate_side_effect_risk": "operation is idempotent",
        "is_idempotent": True,
    },
}


def make_record(tool: str = "metrics.read", action_id: str = "action-1") -> EvidenceRecord:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    request = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id=action_id,
        tool=tool,
        params={"query": "cpu"},
    )
    decision = evaluate(request, bundle, budget_state="attempts 0/3")
    return build_record(request, decision)


def path_for(root: Path, record_id: str) -> Path:
    hex_digest = record_id.removeprefix("sha256:")
    return root / hex_digest[:2] / (hex_digest[2:] + ".json")


def test_put_stores_exact_canonical_bytes(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    result = store.put(record)
    assert result.status is StoreStatus.STORED
    path = path_for(tmp_path, record.record_id)
    assert path.read_bytes() == record.canonical_bytes()


def test_put_is_idempotent(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    assert store.put(record).status is StoreStatus.STORED
    again = store.put(record)
    assert again.status is StoreStatus.ALREADY_PRESENT
    assert path_for(tmp_path, record.record_id).read_bytes() == record.canonical_bytes()


def test_concurrent_put_of_one_record_stores_exactly_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    barrier = Barrier(2)
    publish = FileSystemEvidenceStore._publish

    def coordinated_publish(self: FileSystemEvidenceStore, path: Path, data: bytes) -> bool:
        barrier.wait(10)
        return publish(self, path, data)

    monkeypatch.setattr(FileSystemEvidenceStore, "_publish", coordinated_publish)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: store.put(record), range(2)))
    statuses = {result.status for result in results}
    assert statuses == {StoreStatus.STORED, StoreStatus.ALREADY_PRESENT}
    assert store.get(record.record_id).data == record.canonical_bytes()


def fail_directory_sync(monkeypatch: pytest.MonkeyPatch, directory: Path) -> None:
    real_sync = storage._sync_directory

    def sync(path: Path) -> None:
        if path == directory:
            raise OSError(f"simulated directory sync failure for {directory}")
        real_sync(path)

    monkeypatch.setattr(storage, "_sync_directory", sync)


def test_put_existing_record_still_failing_sync_is_storage_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    fail_directory_sync(monkeypatch, path_for(tmp_path, record.record_id).parent)
    first = store.put(record)
    assert first.status is StoreStatus.STORAGE_FAILURE
    path = path_for(tmp_path, record.record_id)
    assert path.read_bytes() == record.canonical_bytes()
    second = store.put(record)
    assert second.status is StoreStatus.STORAGE_FAILURE


def test_put_existing_record_after_sync_recovers_is_already_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    fail_directory_sync(monkeypatch, path_for(tmp_path, record.record_id).parent)
    assert store.put(record).status is StoreStatus.STORAGE_FAILURE
    path = path_for(tmp_path, record.record_id)
    inode_before = path.stat().st_ino
    monkeypatch.undo()
    result = store.put(record)
    assert result.status is StoreStatus.ALREADY_PRESENT
    assert path.stat().st_ino == inode_before
    assert store.get(record.record_id).data == record.canonical_bytes()


def test_put_cleanup_failure_after_link_is_storage_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    real_unlink = os.unlink

    def failing_unlink(path: object, *args: object, **kwargs: object) -> None:
        if ".tmp-" in os.fspath(path):
            raise OSError("simulated temporary cleanup failure")
        real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", failing_unlink)
    result = store.put(record)
    assert result.status is StoreStatus.STORAGE_FAILURE
    path = path_for(tmp_path, record.record_id)
    assert path.read_bytes() == record.canonical_bytes()
    monkeypatch.undo()
    assert store.put(record).status is StoreStatus.ALREADY_PRESENT


def fail_fsync_for_directory(monkeypatch: pytest.MonkeyPatch, directory: Path) -> None:
    real_open = os.open
    real_fsync = os.fsync
    directory_fds: set[int] = set()

    def open_path(path: str | Path, flags: int, mode: int = 0o777) -> int:
        fd = real_open(path, flags, mode)
        if Path(path) == directory:
            directory_fds.add(fd)
        return fd

    def fsync(fd: int) -> None:
        if fd in directory_fds:
            raise OSError(5, "Input/output error")
        real_fsync(fd)

    monkeypatch.setattr(os, "open", open_path)
    monkeypatch.setattr(os, "fsync", fsync)


def record_directory_syncs(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    real_sync = storage._sync_directory
    calls: list[Path] = []

    def sync(path: Path) -> None:
        calls.append(path)
        real_sync(path)

    monkeypatch.setattr(storage, "_sync_directory", sync)
    return calls


def test_put_root_sync_failure_on_first_shard_use_is_storage_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    fail_fsync_for_directory(monkeypatch, tmp_path)
    first = store.put(record)
    assert first.status is StoreStatus.STORAGE_FAILURE
    assert first.record_id == record.record_id
    assert str(tmp_path) in first.detail
    path = path_for(tmp_path, record.record_id)
    assert not path.exists()
    monkeypatch.undo()
    calls = record_directory_syncs(monkeypatch)
    result = store.put(record)
    assert result.status is StoreStatus.STORED
    assert calls == [tmp_path, path.parent]
    assert path.read_bytes() == record.canonical_bytes()
    assert store.get(record.record_id).data == record.canonical_bytes()


def test_put_root_sync_failure_for_existing_record_is_storage_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    assert store.put(record).status is StoreStatus.STORED
    path = path_for(tmp_path, record.record_id)
    inode_before = path.stat().st_ino
    fail_fsync_for_directory(monkeypatch, tmp_path)
    failed = store.put(record)
    assert failed.status is StoreStatus.STORAGE_FAILURE
    assert failed.record_id == record.record_id
    assert str(tmp_path) in failed.detail
    monkeypatch.undo()
    calls = record_directory_syncs(monkeypatch)
    result = store.put(record)
    assert result.status is StoreStatus.ALREADY_PRESENT
    assert calls == [path.parent, tmp_path]
    assert path.stat().st_ino == inode_before
    assert path.read_bytes() == record.canonical_bytes()


def test_get_returns_verified_bytes(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    store.put(record)
    result = store.get(record.record_id)
    assert result.status is StoreStatus.STORED
    assert result.data == record.canonical_bytes()


def test_get_missing_is_not_found(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    result = store.get(record.record_id)
    assert result.status is StoreStatus.NOT_FOUND
    assert result.data is None


@pytest.mark.parametrize(
    "bad_id",
    [
        "../sha256:abc",
        "sha256:xyz",
        "sha256:" + "A" * 64,
        "sha256:" + "a" * 63,
        "a" * 64,
        "",
        "sha256:" + "a" * 64 + "/../escape",
    ],
)
def test_malformed_identifiers_are_invalid_and_never_paths(tmp_path: Path, bad_id: str) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    result = store.get(bad_id)
    assert result.status is StoreStatus.INVALID_RECORD
    assert list(tmp_path.iterdir()) == []


def test_put_rejects_record_whose_id_does_not_match_its_bytes(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    other = make_record(action_id="action-2")
    tampered = replace(record, record_id=other.record_id)
    result = store.put(tampered)
    assert result.status is StoreStatus.INVALID_RECORD
    assert store.get(other.record_id).status is StoreStatus.NOT_FOUND


def test_conflicting_bytes_under_an_id_fail_closed(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    path = path_for(tmp_path, record.record_id)
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"impostor":true}')
    result = store.put(record)
    assert result.status is StoreStatus.INTEGRITY_CONFLICT
    assert path.read_bytes() == b'{"impostor":true}'


def test_corrupted_stored_record_reads_as_integrity_conflict(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    store.put(record)
    path = path_for(tmp_path, record.record_id)
    data = bytearray(path.read_bytes())
    data[10] ^= 0xFF
    path.write_bytes(bytes(data))
    result = store.get(record.record_id)
    assert result.status is StoreStatus.INTEGRITY_CONFLICT
    assert result.data is None


def test_leftover_temp_file_is_not_a_record(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    record = make_record()
    path = path_for(tmp_path, record.record_id)
    path.parent.mkdir(parents=True)
    (path.parent / ".tmp-abandoned").write_bytes(b"partial")
    assert store.get(record.record_id).status is StoreStatus.NOT_FOUND
    assert store.put(record).status is StoreStatus.STORED
    assert store.get(record.record_id).data == record.canonical_bytes()


def test_storage_failure_is_an_outcome_not_an_exception(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_bytes(b"not a directory")
    store = FileSystemEvidenceStore(blocker)
    result = store.put(make_record())
    assert result.status is StoreStatus.STORAGE_FAILURE
    assert result.detail


def test_distinct_records_store_independently(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    first = make_record(action_id="action-1")
    second = make_record(action_id="action-2")
    assert store.put(first).status is StoreStatus.STORED
    assert store.put(second).status is StoreStatus.STORED
    assert store.get(first.record_id).data == first.canonical_bytes()
    assert store.get(second.record_id).data == second.canonical_bytes()


def test_outcome_taxonomy_is_exactly_the_adr_set() -> None:
    assert {s.value for s in StoreStatus} == {
        "stored",
        "already_present",
        "not_found",
        "invalid_record",
        "integrity_conflict",
        "storage_failure",
    }
