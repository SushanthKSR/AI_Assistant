from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class StatefulMemory:
    id: str
    provider: str
    user_id: str
    project_id: str
    agent_id: str
    session_id: str
    kind: str
    content: str
    metadata: dict[str, object]
    valid_from: str
    valid_to: str
    created_at: str
    updated_at: str


class StatefulMemoryStore:
    """Local contract store for testing stateful memory behavior consistently.

    External adapters can map their APIs onto this contract. This store is also
    useful as a deterministic fallback for local-only behavior and evaluations.
    """

    PROVIDERS = frozenset({"memo", "mem0", "cognee", "graphiti", "letta", "hindsight", "openmemory"})

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS stateful_memories (
                    id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata TEXT NOT NULL,
                    valid_from TEXT NOT NULL,
                    valid_to TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    deleted_at TEXT NOT NULL DEFAULT ''
                )"""
            )
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS stateful_scope ON stateful_memories(provider,user_id,project_id,agent_id)"
            )

    @staticmethod
    def _required(value: str, label: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{label} is required")
        return normalized

    @staticmethod
    def _from_row(row: sqlite3.Row) -> StatefulMemory:
        return StatefulMemory(
            id=row["id"], provider=row["provider"], user_id=row["user_id"],
            project_id=row["project_id"], agent_id=row["agent_id"], session_id=row["session_id"],
            kind=row["kind"], content=row["content"], metadata=json.loads(row["metadata"]),
            valid_from=row["valid_from"], valid_to=row["valid_to"], created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def remember(
        self,
        provider: str,
        content: str,
        *,
        user_id: str,
        project_id: str = "",
        agent_id: str = "",
        session_id: str = "",
        kind: str = "fact",
        metadata: dict[str, object] | None = None,
        valid_from: str = "",
        fact_key: str = "",
    ) -> StatefulMemory:
        provider = self._required(provider, "Provider")
        if provider not in self.PROVIDERS:
            raise ValueError(f"Unsupported stateful-memory provider: {provider}")
        user_id = self._required(user_id, "User id")
        content = self._required(content, "Memory content")
        timestamp = _now()
        details = dict(metadata or {})
        if fact_key:
            details["fact_key"] = fact_key
        with self._lock, self._db:
            if fact_key:
                rows = self._db.execute(
                    """SELECT id,metadata FROM stateful_memories
                       WHERE provider=? AND user_id=? AND project_id=? AND agent_id=?
                         AND deleted_at='' AND valid_to=''""",
                    (provider, user_id, project_id, agent_id),
                ).fetchall()
                for row in rows:
                    if json.loads(row["metadata"]).get("fact_key") == fact_key:
                        self._db.execute(
                            "UPDATE stateful_memories SET valid_to=?,updated_at=? WHERE id=?",
                            (valid_from or timestamp, timestamp, row["id"]),
                        )
            memory_id = f"state-{uuid4().hex}"
            self._db.execute(
                """INSERT INTO stateful_memories
                   (id,provider,user_id,project_id,agent_id,session_id,kind,content,metadata,
                    valid_from,valid_to,created_at,updated_at,deleted_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (memory_id, provider, user_id, project_id, agent_id, session_id, kind, content,
                 json.dumps(details, sort_keys=True), valid_from or timestamp, "", timestamp, timestamp, ""),
            )
        return self.get(memory_id, user_id=user_id)

    def get(self, memory_id: str, *, user_id: str) -> StatefulMemory:
        user_id = self._required(user_id, "User id")
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM stateful_memories WHERE id=? AND user_id=? AND deleted_at=''",
                (memory_id, user_id),
            ).fetchone()
        if row is None:
            raise KeyError("Memory was not found in this user scope")
        return self._from_row(row)

    def search(
        self,
        query: str,
        *,
        user_id: str,
        provider: str = "",
        project_id: str = "",
        agent_id: str = "",
        include_history: bool = False,
    ) -> list[StatefulMemory]:
        user_id = self._required(user_id, "User id")
        if provider and provider not in self.PROVIDERS:
            raise ValueError(f"Unsupported stateful-memory provider: {provider}")
        terms = [term.casefold() for term in query.split() if term.strip()]
        clauses = ["user_id=?", "deleted_at=''"]
        values: list[str] = [user_id]
        for column, value in (("provider", provider), ("project_id", project_id), ("agent_id", agent_id)):
            if value:
                clauses.append(f"{column}=?")
                values.append(value)
        if not include_history:
            clauses.append("valid_to=''")
        with self._lock:
            rows = self._db.execute(
                f"SELECT * FROM stateful_memories WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC",
                values,
            ).fetchall()
        memories = [self._from_row(row) for row in rows]
        if not terms:
            return memories
        return [memory for memory in memories if all(term in memory.content.casefold() for term in terms)]

    def update(self, memory_id: str, content: str, *, user_id: str) -> StatefulMemory:
        current = self.get(memory_id, user_id=user_id)
        timestamp = _now()
        metadata = dict(current.metadata)
        history = list(metadata.get("history", []))
        history.append({"content": current.content, "updated_at": current.updated_at})
        metadata["history"] = history
        with self._lock, self._db:
            self._db.execute(
                "UPDATE stateful_memories SET content=?,metadata=?,updated_at=? WHERE id=? AND user_id=?",
                (self._required(content, "Memory content"), json.dumps(metadata, sort_keys=True), timestamp, memory_id, user_id),
            )
        return self.get(memory_id, user_id=user_id)

    def forget(self, memory_id: str, *, user_id: str) -> None:
        self.get(memory_id, user_id=user_id)
        timestamp = _now()
        with self._lock, self._db:
            self._db.execute(
                "UPDATE stateful_memories SET deleted_at=?,updated_at=? WHERE id=? AND user_id=?",
                (timestamp, timestamp, memory_id, user_id),
            )

    def reflect(self, *, user_id: str, project_id: str, agent_id: str) -> StatefulMemory:
        experiences = self.search(
            "", user_id=user_id, project_id=project_id, agent_id=agent_id, include_history=False,
        )
        source_ids = [memory.id for memory in experiences if memory.kind in {"experience", "decision"}]
        summary = " | ".join(memory.content for memory in experiences if memory.id in source_ids)
        if not summary:
            raise ValueError("No experiences are available to reflect on")
        return self.remember(
            "hindsight", f"Reflection: {summary}", user_id=user_id, project_id=project_id,
            agent_id=agent_id, kind="reflection", metadata={"source_ids": source_ids},
        )

    def export_namespace(self, *, user_id: str, project_id: str = "", agent_id: str = "") -> str:
        memories = self.search(
            "", user_id=user_id, project_id=project_id, agent_id=agent_id, include_history=True,
        )
        return json.dumps({"version": 1, "memories": [asdict(memory) for memory in memories]}, sort_keys=True)

    def import_namespace(
        self,
        payload: str,
        *,
        user_id: str,
        project_id: str = "",
        agent_id: str = "",
    ) -> list[StatefulMemory]:
        document = json.loads(payload)
        if document.get("version") != 1 or not isinstance(document.get("memories"), list):
            raise ValueError("Unsupported memory export")
        imported: list[StatefulMemory] = []
        for item in document["memories"]:
            imported.append(self.remember(
                "openmemory", str(item["content"]), user_id=user_id,
                project_id=project_id or str(item.get("project_id", "")),
                agent_id=agent_id or str(item.get("agent_id", "")),
                session_id=str(item.get("session_id", "")), kind=str(item.get("kind", "fact")),
                metadata={"imported_from": item.get("provider"), "source_id": item.get("id")},
                valid_from=str(item.get("valid_from", "")),
            ))
        return imported

    def close(self) -> None:
        """Release the SQLite handle, primarily for tests and clean shutdowns."""
        with self._lock:
            self._db.close()
