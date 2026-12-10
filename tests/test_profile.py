import ast
import shutil
from pathlib import Path

from aegis import PolicyBundle, ToolCallRequest
from aegis.engine import evaluate
from aegis.evidence import EvidenceRecord, build_record
from aegis.policy import DecisionOutcome
from aegis.storage import FileSystemEvidenceStore, StoreStatus

NETWORK_MODULES = {
    "aiohttp",
    "ftplib",
    "http",
    "imaplib",
    "nntplib",
    "poplib",
    "requests",
    "smtplib",
    "socket",
    "ssl",
    "telnetlib",
    "urllib",
    "websockets",
    "xmlrpc",
}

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


def path_for(root: Path, record_id: str) -> Path:
    hex_digest = record_id.removeprefix("sha256:")
    return root / hex_digest[:2] / (hex_digest[2:] + ".json")


def test_package_imports_no_network_modules() -> None:
    package = Path(__file__).resolve().parent.parent / "src" / "aegis"
    imported: set[str] = set()
    for path in package.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
    assert imported.isdisjoint(NETWORK_MODULES)


def test_unsigned_bundle_loads_and_tampering_changes_computed_hash() -> None:
    bundle = PolicyBundle.from_dict(BUNDLE_DICT)
    request = ToolCallRequest(
        run_id="run-1",
        agent_id="agent-01",
        task_id="task-1",
        action_id="action-1",
        tool="repo.read_file",
        params={"path": "docs/a.txt"},
    )
    decision = evaluate(request, bundle, budget_state="attempts 0/3")
    assert decision.outcome is DecisionOutcome.ALLOW
    assert decision.provenance.policy_hash == bundle.provenance.policy_hash
    tampered_rules: list[dict[str, object]] = [
        {"tool": "repo.read_file", "capability_class": "L1", "authority_tier": "T0"}
    ]
    forged = PolicyBundle.from_dict({**BUNDLE_DICT, "rules": tampered_rules})
    assert forged.provenance.policy_hash != bundle.provenance.policy_hash
    forged_decision = evaluate(request, forged, budget_state="attempts 0/3")
    assert forged_decision.provenance.policy_hash == forged.provenance.policy_hash


def test_store_backup_copy_restores_and_tamper_fails_verification(tmp_path: Path) -> None:
    store = FileSystemEvidenceStore(tmp_path / "store")
    first = make_record("action-1")
    second = make_record("action-2")
    assert store.put(first).status is StoreStatus.STORED
    assert store.put(second).status is StoreStatus.STORED
    backup_root = tmp_path / "backup"
    shutil.copytree(tmp_path / "store", backup_root)
    restored = FileSystemEvidenceStore(backup_root)
    assert restored.get(first.record_id).data == first.canonical_bytes()
    assert restored.get(second.record_id).data == second.canonical_bytes()
    path = path_for(backup_root, first.record_id)
    data = bytearray(path.read_bytes())
    data[10] ^= 0xFF
    path.write_bytes(bytes(data))
    result = restored.get(first.record_id)
    assert result.status is StoreStatus.INTEGRITY_CONFLICT
    assert result.data is None
    assert restored.get(second.record_id).data == second.canonical_bytes()
