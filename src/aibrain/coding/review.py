from __future__ import annotations

from enum import StrEnum


class IsolationMode(StrEnum):
    WORKTREE = "worktree"
    DIRECT = "direct"


class ReviewPolicy(StrEnum):
    NONE = "none"
    RISK_BASED = "risk_based"
    ALWAYS = "always"


class DeliveryMode(StrEnum):
    LOCAL_CHANGES = "local_changes"
    LOCAL_COMMIT = "local_commit"
    GITHUB_PULL_REQUEST = "github_pull_request"


class ChangeRisk(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def requires_review(policy: ReviewPolicy, risk: ChangeRisk) -> bool:
    resolved_policy = ReviewPolicy(policy)
    resolved_risk = ChangeRisk(risk)
    if resolved_policy == ReviewPolicy.NONE:
        return False
    if resolved_policy == ReviewPolicy.ALWAYS:
        return True
    return resolved_risk in {ChangeRisk.MEDIUM, ChangeRisk.HIGH}
