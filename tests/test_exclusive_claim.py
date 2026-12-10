import os
import subprocess
import sys
from pathlib import Path

import pytest

from aegis import PolicyBundle, ToolCallRequest
from aegis.engine import evaluate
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
        {"tool": "repo.read_file", "capability_class": "L0", "authority_tier": "T0"},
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

MISSING_ID = "sha256:" + "0" * 64


def make_record(action_id: str) -> EvidenceRecord:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    request = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id=action_id,
        tool="repo.read_file",
        params={"path": "docs/a.txt"},
    )
    decision = evaluate(request, bundle, budget_state="attempts 0/3")
    return build_record(request, decision)


def test_second_open_fails_closed_and_close_releases_the_claim(tmp_path: Path) -> None:
    root = tmp_path / "store"
    store = FileSystemEvidenceStore(root)
    with pytest.raises(ValueError, match="store already in use"):
        FileSystemEvidenceStore(root)
    assert store.get(MISSING_ID).status is StoreStatus.NOT_FOUND
    store.close()
    reopened = FileSystemEvidenceStore(root)
    assert reopened.get(MISSING_ID).status is StoreStatus.NOT_FOUND
    reopened.close()
    with pytest.raises(ValueError, match="store is closed"):
        reopened.get(MISSING_ID)


def test_process_exit_releases_the_claim_without_cleanup(tmp_path: Path) -> None:
    root = tmp_path / "store"
    src = Path(__file__).resolve().parent.parent / "src"
    script = (
        "import os, sys\n"
        "from pathlib import Path\n"
        "from aegis.storage import FileSystemEvidenceStore\n"
        "FileSystemEvidenceStore(Path(sys.argv[1]))\n"
        "os._exit(0)\n"
    )
    env = {**os.environ, "PYTHONPATH": str(src)}
    subprocess.run(
        [sys.executable, "-c", script, str(root)],
        env=env,
        check=True,
        capture_output=True,
    )
    store = FileSystemEvidenceStore(root)
    assert store.get(MISSING_ID).status is StoreStatus.NOT_FOUND
    store.close()


def test_lock_file_is_a_sibling_and_the_claim_is_per_store(tmp_path: Path) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    first = FileSystemEvidenceStore(first_root)
    second = FileSystemEvidenceStore(second_root)
    record = make_record("action-1")
    assert first.put(record).status is StoreStatus.STORED
    hex_digest = record.record_id.removeprefix("sha256:")
    expected = first_root / hex_digest[:2] / (hex_digest[2:] + ".json")
    files = [path for path in first_root.rglob("*") if path.is_file()]
    assert files == [expected]
    assert (tmp_path / "first.lock").is_file()
    assert (tmp_path / "second.lock").is_file()
    assert second.get(MISSING_ID).status is StoreStatus.NOT_FOUND
    first.close()
    second.close()
