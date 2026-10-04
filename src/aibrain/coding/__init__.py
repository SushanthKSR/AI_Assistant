"""Coding-session lifecycle and execution safety contracts."""

from .executor import (
    CommandApprovalRequiredError,
    CommandRejectedError,
    CommandResult,
    CommandRunner,
)
from .policy import CommandDecision, CommandPolicy, CommandRequest, PolicyVerdict
from .review import ChangeRisk, DeliveryMode, IsolationMode, ReviewPolicy, requires_review
from .reverse_engineering import (
    ReaAdapter,
    ReaStatus,
    ReverseEngineeringError,
    ReverseEngineeringTargetKind,
)
from .sessions import CodingSession, CodingSessionStore, SessionStatus, WorkspaceTrust
from .workspaces import GitWorkspaceManager, PreparedWorkspace, WorkspacePreparationError

__all__ = [
    "CodingSession",
    "CodingSessionStore",
    "ChangeRisk",
    "CommandApprovalRequiredError",
    "CommandDecision",
    "CommandPolicy",
    "CommandRejectedError",
    "CommandRequest",
    "CommandResult",
    "CommandRunner",
    "DeliveryMode",
    "GitWorkspaceManager",
    "IsolationMode",
    "PolicyVerdict",
    "PreparedWorkspace",
    "ReviewPolicy",
    "ReaAdapter",
    "ReaStatus",
    "ReverseEngineeringError",
    "ReverseEngineeringTargetKind",
    "SessionStatus",
    "WorkspaceTrust",
    "WorkspacePreparationError",
    "requires_review",
]
