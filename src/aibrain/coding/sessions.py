from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from threading import RLock
from time import time
from uuid import uuid4

from ..security import safe_path
from .review import DeliveryMode, IsolationMode, ReviewPolicy


class SessionStatus(StrEnum):
    CREATED = "created"
    PLANNING = "planning"
    READY = "ready"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkspaceTrust(StrEnum):
    UNTRUSTED = "untrusted"
    TRUSTED = "trusted"


_TRANSITIONS: dict[SessionStatus, frozenset[SessionStatus]] = {
    SessionStatus.CREATED: frozenset({SessionStatus.PLANNING, SessionStatus.CANCELLED}),
    SessionStatus.PLANNING: frozenset({SessionStatus.READY, SessionStatus.FAILED, SessionStatus.CANCELLED}),
    SessionStatus.READY: frozenset({SessionStatus.RUNNING, SessionStatus.CANCELLED}),
    SessionStatus.RUNNING: frozenset(
        {SessionStatus.AWAITING_APPROVAL, SessionStatus.COMPLETED, SessionStatus.FAILED, SessionStatus.CANCELLED}
    ),
    SessionStatus.AWAITING_APPROVAL: frozenset(
        {SessionStatus.RUNNING, SessionStatus.FAILED, SessionStatus.CANCELLED}
    ),
    SessionStatus.COMPLETED: frozenset(),
    SessionStatus.FAILED: frozenset(),
    SessionStatus.CANCELLED: frozenset(),
}


@dataclass(frozen=True, slots=True)
class CodingSession:
    id: str
    title: str
    objective: str
    workspace: Path
    trust: WorkspaceTrust
    isolation: IsolationMode
    review_policy: ReviewPolicy
    delivery: DeliveryMode
    status: SessionStatus
    created_at: float
    updated_at: float
    error: str = ""

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "objective": self.objective,
            "workspace": str(self.workspace),
            "trust": self.trust.value,
            "isolation": self.isolation.value,
            "review_policy": self.review_policy.value,
            "delivery": self.delivery.value,
            "status": self.status.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "error": self.error,
        }


class CodingSessionStore:
    """Persistent, transition-checked lifecycle storage for coding sessions."""

    def __init__(self, path: Path, allowed_roots: list[Path]):
        if not allowed_roots:
            raise ValueError("At least one approved workspace root is required")
        path.parent.mkdir(parents=True, exist_ok=True)
        self._allowed_roots = [root.resolve() for root in allowed_roots]
        self._lock = RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS coding_sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    workspace TEXT NOT NULL,
                    trust TEXT NOT NULL,
                    isolation TEXT NOT NULL DEFAULT 'worktree',
                    review_policy TEXT NOT NULL DEFAULT 'risk_based',
                    delivery TEXT NOT NULL DEFAULT 'local_changes',
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    error TEXT NOT NULL DEFAULT ''
                )"""
            )
            columns = {row[1] for row in self._db.execute("PRAGMA table_info(coding_sessions)")}
            migrations = {
                "isolation": "ALTER TABLE coding_sessions ADD COLUMN isolation TEXT NOT NULL DEFAULT 'worktree'",
                "review_policy": "ALTER TABLE coding_sessions ADD COLUMN review_policy TEXT NOT NULL DEFAULT 'risk_based'",
                "delivery": "ALTER TABLE coding_sessions ADD COLUMN delivery TEXT NOT NULL DEFAULT 'local_changes'",
            }
            for column, statement in migrations.items():
                if column not in columns:
                    self._db.execute(statement)

    @staticmethod
    def _from_row(row: sqlite3.Row) -> CodingSession:
        return CodingSession(
            id=row["id"],
            title=row["title"],
            objective=row["objective"],
            workspace=Path(row["workspace"]),
            trust=WorkspaceTrust(row["trust"]),
            isolation=IsolationMode(row["isolation"]),
            review_policy=ReviewPolicy(row["review_policy"]),
            delivery=DeliveryMode(row["delivery"]),
            status=SessionStatus(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            error=row["error"],
        )

    def create(
        self,
        objective: str,
        workspace: str | Path,
        *,
        title: str = "",
        trust: WorkspaceTrust = WorkspaceTrust.UNTRUSTED,
        isolation: IsolationMode = IsolationMode.WORKTREE,
        review_policy: ReviewPolicy = ReviewPolicy.RISK_BASED,
        delivery: DeliveryMode = DeliveryMode.LOCAL_CHANGES,
    ) -> CodingSession:
        objective = objective.strip()
        if not objective:
            raise ValueError("A coding objective is required")
        if len(objective) > 20_000:
            raise ValueError("The coding objective is too long")
        resolved_workspace = safe_path(workspace, self._allowed_roots)
        if not resolved_workspace.is_dir():
            raise NotADirectoryError(resolved_workspace)
        normalized_title = title.strip() or objective.splitlines()[0][:80]
        if len(normalized_title) > 120:
            raise ValueError("The session title must be 120 characters or fewer")
        now = time()
        session = CodingSession(
            id=str(uuid4()),
            title=normalized_title,
            objective=objective,
            workspace=resolved_workspace,
            trust=WorkspaceTrust(trust),
            isolation=IsolationMode(isolation),
            review_policy=ReviewPolicy(review_policy),
            delivery=DeliveryMode(delivery),
            status=SessionStatus.CREATED,
            created_at=now,
            updated_at=now,
        )
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO coding_sessions
                   (id,title,objective,workspace,trust,isolation,review_policy,delivery,status,created_at,updated_at,error)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    session.id,
                    session.title,
                    session.objective,
                    str(session.workspace),
                    session.trust.value,
                    session.isolation.value,
                    session.review_policy.value,
                    session.delivery.value,
                    session.status.value,
                    session.created_at,
                    session.updated_at,
                    session.error,
                ),
            )
        return session

    def get(self, session_id: str) -> CodingSession:
        with self._lock:
            row = self._db.execute("SELECT * FROM coding_sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown coding session: {session_id}")
        return self._from_row(row)

    def recent(self, limit: int = 20) -> list[CodingSession]:
        bounded_limit = min(max(limit, 1), 100)
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM coding_sessions ORDER BY updated_at DESC LIMIT ?", (bounded_limit,)
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def transition(self, session_id: str, status: SessionStatus, *, error: str = "") -> CodingSession:
        target = SessionStatus(status)
        with self._lock, self._db:
            current = self.get(session_id)
            if target not in _TRANSITIONS[current.status]:
                raise ValueError(f"Invalid coding-session transition: {current.status.value} -> {target.value}")
            if target == SessionStatus.FAILED and not error.strip():
                raise ValueError("Failed sessions require an error message")
            updated_at = time()
            self._db.execute(
                "UPDATE coding_sessions SET status = ?, updated_at = ?, error = ? WHERE id = ?",
                (target.value, updated_at, error.strip(), session_id),
            )
        return self.get(session_id)

    def cancel(self, session_id: str) -> CodingSession:
        return self.transition(session_id, SessionStatus.CANCELLED)
