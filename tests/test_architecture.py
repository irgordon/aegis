import ast
from pathlib import Path

import aegis

SRC = Path(__file__).resolve().parent.parent / "src" / "aegis"
TCB_MODULES = {"mediator.py", "storage.py"}
FORBIDDEN_IMPORTS = {"os", "shutil", "subprocess"}
FORBIDDEN_CALLS = {
    "open",
    "read_bytes",
    "read_text",
    "write_bytes",
    "write_text",
    "unlink",
    "remove",
    "rename",
    "replace",
    "mkdir",
    "rmdir",
    "symlink_to",
    "touch",
    "chmod",
}


def module_violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    violations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in FORBIDDEN_IMPORTS:
                    violations.append(f"{path.name}: imports {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in FORBIDDEN_IMPORTS:
                violations.append(f"{path.name}: imports from {node.module}")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
                violations.append(f"{path.name}: calls {func.id}")
            elif isinstance(func, ast.Attribute) and func.attr in FORBIDDEN_CALLS:
                violations.append(f"{path.name}: calls .{func.attr}")
    return violations


def test_only_tcb_modules_touch_the_filesystem() -> None:
    violations: list[str] = []
    for path in sorted(SRC.glob("*.py")):
        if path.name in TCB_MODULES:
            continue
        violations.extend(module_violations(path))
    assert violations == []


def test_public_surface_is_exactly_the_boundary_api() -> None:
    assert set(aegis.__all__) == {
        "BoundaryResult",
        "ExecutionBoundary",
        "ExecutionResult",
        "ExecutionStatus",
        "PolicyBundle",
        "PolicyDecision",
        "TaskScope",
        "ToolCallRequest",
        "__version__",
    }
    assert not hasattr(aegis, "RepositoryMediator")
    assert not hasattr(aegis, "evaluate")
    assert not hasattr(aegis, "build_record")


def test_boundary_does_not_expose_its_mediator(tmp_path: Path) -> None:
    from aegis import ExecutionBoundary, PolicyBundle
    from aegis.storage import FileSystemEvidenceStore

    boundary = ExecutionBoundary(
        PolicyBundle.from_dict(MINIMAL_BUNDLE),
        tmp_path / "repo",
        FileSystemEvidenceStore(tmp_path / "evidence"),
    )
    public = [name for name in vars(boundary) if not name.startswith("_")]
    assert public == []
    assert not hasattr(boundary, "mediator")


MINIMAL_BUNDLE: dict[str, object] = {
    "policy_version": "1.1",
    "policy_hash": "sha256:abc",
    "policy_bundle_id": "bundle-7",
    "signer_identity": "ian",
    "deployed_at": "2026-12-08T00:00:00Z",
    "environment": "production",
    "rules": [],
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
