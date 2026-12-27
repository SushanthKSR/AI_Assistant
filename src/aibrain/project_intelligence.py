from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Iterable
from uuid import uuid4

from .stateful_memory import StatefulMemoryStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class ProjectManifest:
    id: str
    owner_id: str
    name: str
    objective: str
    constraints: tuple[str, ...]
    metadata: dict[str, object]
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class ProjectArtifact:
    id: str
    project_id: str
    kind: str
    title: str
    summary: str
    source_uri: str
    content_hash: str
    metadata: dict[str, object]
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class ProjectDecision:
    id: str
    project_id: str
    question: str
    options: tuple[str, ...]
    chosen_option: str
    rationale: str
    assumptions: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    confidence: float
    reversibility: str
    status: str
    outcome: str
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class ProjectCheckpoint:
    id: str
    project_id: str
    session_id: str
    summary: str
    completed: tuple[str, ...]
    changed: tuple[str, ...]
    blockers: tuple[str, ...]
    next_steps: tuple[str, ...]
    created_at: str


@dataclass(frozen=True, slots=True)
class ContextPack:
    project_id: str
    query: str
    text: str
    estimated_tokens: int
    included_ids: tuple[str, ...]
    omitted_items: int

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


class ProjectIntelligenceStore:
    """Canonical project, artifact, decision, and checkpoint registry."""

    DECISION_STATUSES = frozenset({"proposed", "approved", "rejected", "superseded"})
    REVERSIBILITY = frozenset({"reversible", "costly", "irreversible"})

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, name TEXT NOT NULL,
                    objective TEXT NOT NULL, constraints TEXT NOT NULL, metadata TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS projects_owner ON projects(owner_id,updated_at);
                CREATE TABLE IF NOT EXISTS project_artifacts (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL,
                    title TEXT NOT NULL, summary TEXT NOT NULL, source_uri TEXT NOT NULL,
                    content_hash TEXT NOT NULL, metadata TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(id)
                );
                CREATE INDEX IF NOT EXISTS artifacts_project ON project_artifacts(project_id,updated_at);
                CREATE TABLE IF NOT EXISTS project_decisions (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, question TEXT NOT NULL,
                    options TEXT NOT NULL, chosen_option TEXT NOT NULL, rationale TEXT NOT NULL,
                    assumptions TEXT NOT NULL, evidence_ids TEXT NOT NULL, confidence REAL NOT NULL,
                    reversibility TEXT NOT NULL, status TEXT NOT NULL, outcome TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(id)
                );
                CREATE INDEX IF NOT EXISTS decisions_project ON project_decisions(project_id,status,updated_at);
                CREATE TABLE IF NOT EXISTS project_checkpoints (
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, session_id TEXT NOT NULL,
                    summary TEXT NOT NULL, completed TEXT NOT NULL, changed TEXT NOT NULL,
                    blockers TEXT NOT NULL, next_steps TEXT NOT NULL, created_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(id)
                );
                CREATE INDEX IF NOT EXISTS checkpoints_project ON project_checkpoints(project_id,created_at);
                """
            )

    @staticmethod
    def _required(value: str, label: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError(f"{label} is required")
        return value

    @staticmethod
    def _manifest(row: sqlite3.Row) -> ProjectManifest:
        return ProjectManifest(
            id=row["id"], owner_id=row["owner_id"], name=row["name"],
            objective=row["objective"], constraints=tuple(json.loads(row["constraints"])),
            metadata=json.loads(row["metadata"]), created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _artifact(row: sqlite3.Row) -> ProjectArtifact:
        return ProjectArtifact(
            id=row["id"], project_id=row["project_id"], kind=row["kind"],
            title=row["title"], summary=row["summary"], source_uri=row["source_uri"],
            content_hash=row["content_hash"], metadata=json.loads(row["metadata"]),
            created_at=row["created_at"], updated_at=row["updated_at"],
        )

    @staticmethod
    def _decision(row: sqlite3.Row) -> ProjectDecision:
        return ProjectDecision(
            id=row["id"], project_id=row["project_id"], question=row["question"],
            options=tuple(json.loads(row["options"])), chosen_option=row["chosen_option"],
            rationale=row["rationale"], assumptions=tuple(json.loads(row["assumptions"])),
            evidence_ids=tuple(json.loads(row["evidence_ids"])), confidence=float(row["confidence"]),
            reversibility=row["reversibility"], status=row["status"], outcome=row["outcome"],
            created_at=row["created_at"], updated_at=row["updated_at"],
        )

    @staticmethod
    def _checkpoint(row: sqlite3.Row) -> ProjectCheckpoint:
        return ProjectCheckpoint(
            id=row["id"], project_id=row["project_id"], session_id=row["session_id"],
            summary=row["summary"], completed=tuple(json.loads(row["completed"])),
            changed=tuple(json.loads(row["changed"])), blockers=tuple(json.loads(row["blockers"])),
            next_steps=tuple(json.loads(row["next_steps"])), created_at=row["created_at"],
        )

    def create_project(
        self,
        *,
        owner_id: str,
        name: str,
        objective: str,
        constraints: Iterable[str] = (),
        metadata: dict[str, object] | None = None,
    ) -> ProjectManifest:
        owner_id = self._required(owner_id, "Owner id")
        name = self._required(name, "Project name")
        objective = self._required(objective, "Project objective")
        timestamp = _now()
        project_id = f"project-{uuid4().hex}"
        normalized_constraints = tuple(dict.fromkeys(item.strip() for item in constraints if item.strip()))
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO projects VALUES(?,?,?,?,?,?,?,?)",
                (project_id, owner_id, name, objective, _json(normalized_constraints),
                 _json(metadata or {}), timestamp, timestamp),
            )
        return self.get_project(project_id, owner_id=owner_id)

    def get_project(self, project_id: str, *, owner_id: str) -> ProjectManifest:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM projects WHERE id=? AND owner_id=?", (project_id, owner_id),
            ).fetchone()
        if row is None:
            raise KeyError("Project was not found in this owner scope")
        return self._manifest(row)

    def projects(self, *, owner_id: str) -> list[ProjectManifest]:
        owner_id = self._required(owner_id, "Owner id")
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM projects WHERE owner_id=? ORDER BY updated_at DESC",
                (owner_id,),
            ).fetchall()
        return [self._manifest(row) for row in rows]

    def project_summary(self, project_id: str, *, owner_id: str) -> dict[str, object]:
        project = self.get_project(project_id, owner_id=owner_id)
        artifacts = self.artifacts(project_id, owner_id=owner_id)
        decisions = self.decisions(project_id, owner_id=owner_id)
        try:
            checkpoint = self.latest_checkpoint(project_id, owner_id=owner_id)
        except KeyError:
            checkpoint = None
        return {
            "id": project.id,
            "name": project.name,
            "objective": project.objective,
            "constraints": list(project.constraints),
            "metadata": project.metadata,
            "artifacts": [asdict(item) for item in artifacts],
            "decisions": [asdict(item) for item in decisions],
            "checkpoint": asdict(checkpoint) if checkpoint else None,
            "updated_at": project.updated_at,
        }

    def add_artifact(
        self,
        project_id: str,
        *,
        owner_id: str,
        kind: str,
        title: str,
        summary: str,
        source_uri: str = "",
        content_hash: str = "",
        metadata: dict[str, object] | None = None,
    ) -> ProjectArtifact:
        self.get_project(project_id, owner_id=owner_id)
        timestamp = _now()
        artifact_id = f"artifact-{uuid4().hex}"
        digest = content_hash or sha256(f"{title}\n{summary}\n{source_uri}".encode()).hexdigest()
        with self._lock, self._db:
            duplicate = self._db.execute(
                "SELECT * FROM project_artifacts WHERE project_id=? AND content_hash=?",
                (project_id, digest),
            ).fetchone()
            if duplicate is not None:
                return self._artifact(duplicate)
            self._db.execute(
                """INSERT INTO project_artifacts
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (artifact_id, project_id, self._required(kind, "Artifact kind"),
                 self._required(title, "Artifact title"), self._required(summary, "Artifact summary"),
                 source_uri.strip(), digest, _json(metadata or {}), timestamp, timestamp),
            )
        return self.get_artifact(artifact_id, project_id=project_id, owner_id=owner_id)

    def get_artifact(self, artifact_id: str, *, project_id: str, owner_id: str) -> ProjectArtifact:
        self.get_project(project_id, owner_id=owner_id)
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM project_artifacts WHERE id=? AND project_id=?",
                (artifact_id, project_id),
            ).fetchone()
        if row is None:
            raise KeyError("Artifact was not found in this project")
        return self._artifact(row)

    def artifacts(self, project_id: str, *, owner_id: str) -> list[ProjectArtifact]:
        self.get_project(project_id, owner_id=owner_id)
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM project_artifacts WHERE project_id=? ORDER BY updated_at DESC",
                (project_id,),
            ).fetchall()
        return [self._artifact(row) for row in rows]

    def record_decision(
        self,
        project_id: str,
        *,
        owner_id: str,
        question: str,
        options: Iterable[str],
        chosen_option: str = "",
        rationale: str = "",
        assumptions: Iterable[str] = (),
        evidence_ids: Iterable[str] = (),
        confidence: float = 0.0,
        reversibility: str = "reversible",
        status: str = "proposed",
    ) -> ProjectDecision:
        self.get_project(project_id, owner_id=owner_id)
        if status not in self.DECISION_STATUSES:
            raise ValueError(f"Unsupported decision status: {status}")
        if reversibility not in self.REVERSIBILITY:
            raise ValueError(f"Unsupported reversibility: {reversibility}")
        if not 0 <= confidence <= 1:
            raise ValueError("Decision confidence must be between 0 and 1")
        normalized_options = tuple(dict.fromkeys(item.strip() for item in options if item.strip()))
        if not normalized_options:
            raise ValueError("At least one decision option is required")
        if chosen_option and chosen_option not in normalized_options:
            raise ValueError("Chosen option must be one of the recorded options")
        decision_id = f"decision-{uuid4().hex}"
        timestamp = _now()
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO project_decisions
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (decision_id, project_id, self._required(question, "Decision question"),
                 _json(normalized_options), chosen_option, rationale.strip(),
                 _json(tuple(assumptions)), _json(tuple(evidence_ids)), confidence,
                 reversibility, status, "", timestamp, timestamp),
            )
        return self.get_decision(decision_id, project_id=project_id, owner_id=owner_id)

    def get_decision(self, decision_id: str, *, project_id: str, owner_id: str) -> ProjectDecision:
        self.get_project(project_id, owner_id=owner_id)
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM project_decisions WHERE id=? AND project_id=?",
                (decision_id, project_id),
            ).fetchone()
        if row is None:
            raise KeyError("Decision was not found in this project")
        return self._decision(row)

    def resolve_decision(
        self,
        decision_id: str,
        *,
        project_id: str,
        owner_id: str,
        chosen_option: str,
        rationale: str,
        confidence: float,
        status: str = "approved",
    ) -> ProjectDecision:
        current = self.get_decision(decision_id, project_id=project_id, owner_id=owner_id)
        if status not in {"approved", "rejected", "superseded"}:
            raise ValueError("Resolution status must be approved, rejected, or superseded")
        if chosen_option and chosen_option not in current.options:
            raise ValueError("Chosen option must be one of the recorded options")
        if not 0 <= confidence <= 1:
            raise ValueError("Decision confidence must be between 0 and 1")
        with self._lock, self._db:
            self._db.execute(
                """UPDATE project_decisions
                   SET chosen_option=?,rationale=?,confidence=?,status=?,updated_at=?
                   WHERE id=? AND project_id=?""",
                (chosen_option, rationale.strip(), confidence, status, _now(), decision_id, project_id),
            )
        return self.get_decision(decision_id, project_id=project_id, owner_id=owner_id)

    def decisions(self, project_id: str, *, owner_id: str) -> list[ProjectDecision]:
        self.get_project(project_id, owner_id=owner_id)
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM project_decisions WHERE project_id=? ORDER BY updated_at DESC",
                (project_id,),
            ).fetchall()
        return [self._decision(row) for row in rows]

    def save_checkpoint(
        self,
        project_id: str,
        *,
        owner_id: str,
        session_id: str,
        summary: str,
        completed: Iterable[str] = (),
        changed: Iterable[str] = (),
        blockers: Iterable[str] = (),
        next_steps: Iterable[str] = (),
    ) -> ProjectCheckpoint:
        self.get_project(project_id, owner_id=owner_id)
        checkpoint_id = f"checkpoint-{uuid4().hex}"
        timestamp = _now()
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO project_checkpoints VALUES(?,?,?,?,?,?,?,?,?)",
                (checkpoint_id, project_id, self._required(session_id, "Session id"),
                 self._required(summary, "Checkpoint summary"), _json(tuple(completed)),
                 _json(tuple(changed)), _json(tuple(blockers)), _json(tuple(next_steps)), timestamp),
            )
        return self.latest_checkpoint(project_id, owner_id=owner_id)

    def latest_checkpoint(self, project_id: str, *, owner_id: str) -> ProjectCheckpoint:
        self.get_project(project_id, owner_id=owner_id)
        with self._lock:
            row = self._db.execute(
                """SELECT * FROM project_checkpoints WHERE project_id=?
                   ORDER BY created_at DESC LIMIT 1""",
                (project_id,),
            ).fetchone()
        if row is None:
            raise KeyError("No checkpoint exists for this project")
        return self._checkpoint(row)

    def close(self) -> None:
        with self._lock:
            self._db.close()


class ContextCompiler:
    """Build a small, provenance-preserving context pack for one project task."""

    def __init__(self, store: ProjectIntelligenceStore, memories: StatefulMemoryStore):
        self.store = store
        self.memories = memories

    @staticmethod
    def _score(query: str, text: str, *, base: int = 0) -> int:
        terms = {term.casefold() for term in query.split() if len(term) > 1}
        haystack = text.casefold()
        return base + sum(3 for term in terms if term in haystack)

    @staticmethod
    def _fit(sections: list[tuple[int, str, str]], max_chars: int) -> tuple[str, tuple[str, ...], int]:
        chosen: list[str] = []
        identifiers: list[str] = []
        used = 0
        for _, identifier, text in sorted(sections, key=lambda item: item[0], reverse=True):
            remaining = max_chars - used
            if remaining <= 80:
                break
            candidate = text if len(text) <= remaining else text[: max(0, remaining - 1)].rstrip() + "…"
            chosen.append(candidate)
            identifiers.append(identifier)
            used += len(candidate) + 2
        return "\n\n".join(chosen), tuple(identifiers), len(sections) - len(chosen)

    def compile(
        self,
        project_id: str,
        *,
        owner_id: str,
        query: str,
        max_tokens: int = 1200,
    ) -> ContextPack:
        if max_tokens < 128:
            raise ValueError("Context budget must be at least 128 tokens")
        project = self.store.get_project(project_id, owner_id=owner_id)
        sections: list[tuple[int, str, str]] = [(
            1000,
            project.id,
            f"PROJECT\nName: {project.name}\nObjective: {project.objective}\n"
            f"Constraints: {'; '.join(project.constraints) or 'None recorded'}",
        )]
        try:
            checkpoint = self.store.latest_checkpoint(project_id, owner_id=owner_id)
        except KeyError:
            pass
        else:
            sections.append((
                900,
                checkpoint.id,
                "LATEST CHECKPOINT\n"
                f"Summary: {checkpoint.summary}\n"
                f"Changed: {'; '.join(checkpoint.changed) or 'None'}\n"
                f"Blockers: {'; '.join(checkpoint.blockers) or 'None'}\n"
                f"Next: {'; '.join(checkpoint.next_steps) or 'None'}",
            ))
        for decision in self.store.decisions(project_id, owner_id=owner_id):
            text = (
                f"DECISION [{decision.status}] {decision.question}\n"
                f"Choice: {decision.chosen_option or 'Pending'}; confidence={decision.confidence:.2f}; "
                f"reversibility={decision.reversibility}\nRationale: {decision.rationale or 'Not recorded'}"
            )
            status_bonus = 120 if decision.status == "approved" else 40
            sections.append((self._score(query, text, base=500 + status_bonus), decision.id, text))
        for artifact in self.store.artifacts(project_id, owner_id=owner_id):
            text = (
                f"ARTIFACT [{artifact.kind}] {artifact.title}\n{artifact.summary}\n"
                f"Source: {artifact.source_uri or artifact.content_hash}"
            )
            sections.append((self._score(query, text, base=300), artifact.id, text))
        for memory in self.memories.search(
            query,
            user_id=owner_id,
            project_id=project_id,
            include_history=False,
        ):
            text = f"MEMORY [{memory.provider}/{memory.kind}]\n{memory.content}"
            sections.append((self._score(query, text, base=400), memory.id, text))
        max_chars = max_tokens * 4
        text, included, omitted = self._fit(sections, max_chars)
        return ContextPack(
            project_id=project_id,
            query=query,
            text=text,
            estimated_tokens=(len(text) + 3) // 4,
            included_ids=included,
            omitted_items=omitted,
        )


class ProjectIntelligenceKernel:
    """Project-agnostic facade shared by agents, skills, and model adapters."""

    def __init__(self, path: Path, memories: StatefulMemoryStore):
        self.store = ProjectIntelligenceStore(path)
        self.context = ContextCompiler(self.store, memories)

    def close(self) -> None:
        self.store.close()
