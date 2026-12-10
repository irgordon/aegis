"""AEGIS — a constrained mediation layer between an LLM and a repository.

The public execution surface is the execution boundary (ADR-0011):
ExecutionBoundary, with the types a caller needs to present a request and
read back its decision and execution result. The decision core and the
mediator are internal composition modules, not public execution surface.
"""

from aegis.api import ToolCallRequest
from aegis.boundary import BoundaryResult, ExecutionBoundary
from aegis.engine import PolicyBundle
from aegis.mediator import ExecutionResult, ExecutionStatus
from aegis.policy import PolicyDecision
from aegis.scope import TaskScope

__version__ = "1.0.0-rc1"

__all__ = [
    "BoundaryResult",
    "ExecutionBoundary",
    "ExecutionResult",
    "ExecutionStatus",
    "PolicyBundle",
    "PolicyDecision",
    "TaskScope",
    "ToolCallRequest",
    "__version__",
]
