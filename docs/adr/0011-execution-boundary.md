# ADR-0011: The execution boundary — one public path to the repository

## Status

Accepted (2026-12-08, under Ian's Boundary Enforcement authorization; the eight stop conditions from that authorization are resolved here before implementation)

## Context

The roadmap's Boundary Enforcement milestone requires the mediated repository boundary to be mechanically unavoidable for supported operations: no path from a request to a repository change may skip the policy decision, the exact request binding, task scope, or the Repository Mediator. Phases 1–4 built those components; this phase defines the single public surface that composes them and the rules that keep it single.

## Decision

### 1. What is repository-affecting in this release

The three supported operations — `repo.read_file`, `repo.write_file`, `repo.create_file` — are the repository-affecting set. **Reads are included.** Read authority is scope-governed (ADR-0010 grants `read` as a distinct permission), so an unmediated read path would bypass task scope just as an unmediated write would bypass it for mutation. No operation is excluded without a contract decision, and none is made here.

### 2. The public boundary and its wiring

`aegis.boundary.ExecutionBoundary` is the single public execution boundary. It is constructed with a `PolicyBundle` and a repository root path, and it **owns** its `RepositoryMediator` instance — callers never construct or receive the mediator from the boundary. Its one entry point:

```text
execute(request, *, task_scope=None, budget_state, budget_exhausted=False, approved=False) -> BoundaryResult
```

The boundary coordinates only: it evaluates the request with the decision core, and invokes the mediator **only** when the outcome is ALLOW. `BoundaryResult` carries the `PolicyDecision` and, when mediation was invoked, the `ExecutionResult` (otherwise `None`). The boundary does not reinterpret policy, does not acquire approval, and performs no filesystem access of its own.

### 3. Rejection of unsupported and direct attempts

An unsupported tool presented to the boundary is denied by the decision core (unknown tool) and never reaches the mediator. A repository operation whose decision is not ALLOW returns at the boundary with no execution. Direct use of the mediator outside the boundary is addressed in §4–§5: the mediator is not part of the package's public exports, and the trusted-computing-base rules are test-enforced.

### 4. Enforcement is architectural, and is stated honestly

Python import visibility alone is **not** enforcement, and this ADR does not claim it is. Within one Python process, a determined in-process caller can import internal modules; no library-level mechanism in the stdlib prevents that, and pretending otherwise would overstate the boundary. Enforcement in this release is therefore: (a) a defined public API (§6) in which the boundary is the only execution surface; (b) a trusted computing base (§5) limiting which modules may touch the filesystem at all; and (c) architectural tests (§6 of the authorization: source-level AST scans plus public-surface assertions) that fail the build if any module outside the TCB acquires a filesystem-mutation primitive or the public surface grows an alternative execution path. The boundary is a contract-and-architecture guarantee for application code built on AEGIS, not a sandbox against malicious in-process code.

### 5. Trusted computing base

Exactly two modules may use filesystem primitives:

- `aegis.mediator` — repository operations, beneath its configured root only.
- `aegis.storage` — evidence persistence, beneath its evidence root only. It is in the TCB for the evidence domain; it performs no repository operations and knows nothing of requests, decisions, or scope.

Every other module — `aegis.api`, `aegis.policy`, `aegis.scope`, `aegis.engine`, `aegis.evidence`, `aegis.fsm`, and `aegis.boundary` itself — must contain no filesystem access primitives (no `open`, no `os` mutation calls, no `pathlib` write methods, no `shutil`, no `subprocess`). The decision core's purity (POLICY_ENGINE: Side-Effect Free Requirement) is a special case of this rule.

### 6. Public API and compatibility

The package-level public API (`aegis/__init__.py`) exports the boundary and the types a caller needs to use it: `ExecutionBoundary`, `BoundaryResult`, `ToolCallRequest`, `PolicyBundle`, `TaskScope`, `PolicyDecision`, `ExecutionResult`, `ExecutionStatus`. The mediator and engine remain importable from their own modules for internal composition and testing — existing callers and tests are unaffected, no signatures change — but they are not public execution surface, and application code that executes through them is outside this contract. Evidence creation and persistence keep their own module-level surfaces (`aegis.evidence`, `aegis.storage`); they are not execution paths.

## Consequences

- Application code has exactly one documented way to affect the repository, and the full authorization chain — decision, fingerprint, scope, mediation — runs on every call through it.
- The architectural tests make the TCB a build gate: adding a filesystem primitive to a non-TCB module, or an execution export to the public surface, fails verification until this ADR is revisited.
- Approval acquisition, HITL escalation, FSM transitions, and execution-result evidence completion remain later milestones, untouched by this phase.
