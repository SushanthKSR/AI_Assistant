from __future__ import annotations

import sqlite3
from hashlib import sha256
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from threading import RLock
from time import time


class FeatureChoice(StrEnum):
    ASK = "ask"
    ENABLED = "enabled"
    DISABLED = "disabled"


class FeatureConsentRequired(PermissionError):
    def __init__(self, feature_id: str, choice: FeatureChoice):
        self.feature_id = feature_id
        self.choice = choice
        if choice == FeatureChoice.ASK:
            message = f"Feature requires a user choice before use: {feature_id}"
        else:
            message = f"Feature is disabled by the user: {feature_id}"
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class FeatureDefinition:
    id: str
    name: str
    description: str
    default: FeatureChoice = FeatureChoice.ASK


DEFAULT_FEATURES: tuple[FeatureDefinition, ...] = (
    FeatureDefinition(
        "coding.read_repository",
        "Read project files",
        "Inspect and search files inside an approved project folder.",
        FeatureChoice.ENABLED,
    ),
    FeatureDefinition(
        "coding.autonomous_edits",
        "Edit project files",
        "Allow the coding agent to modify files inside the selected workspace.",
    ),
    FeatureDefinition(
        "coding.run_tests",
        "Run project tests",
        "Execute recognized test and static-analysis commands in trusted workspaces.",
    ),
    FeatureDefinition(
        "coding.isolated_worktrees",
        "Use isolated Git worktrees",
        "Create a separate branch and checkout for a coding session.",
    ),
    FeatureDefinition(
        "coding.network_access",
        "Allow coding network access",
        "Permit approved coding tools to contact external services.",
    ),
    FeatureDefinition(
        "coding.reverse_engineering",
        "Reverse engineering",
        "Inspect selected websites, Electron applications, or binaries using a configured REA adapter.",
    ),
    FeatureDefinition(
        "coding.local_commit",
        "Create local commits",
        "Allow completed coding work to be committed locally.",
    ),
    FeatureDefinition(
        "coding.github_pull_request",
        "Create GitHub pull requests",
        "Allow a completed session to push a branch and create a GitHub pull request.",
    ),
    FeatureDefinition(
        "memory.session_continuity",
        "Cross-session coding memory",
        "Retain selected coding context so later sessions can continue without starting over.",
    ),
    FeatureDefinition(
        "memory.cross_agent",
        "Cross-agent memory",
        "Share selected memories between enabled agent backends.",
    ),
    FeatureDefinition(
        "intelligence.project_context",
        "Project context compiler",
        "Build token-budgeted context from project artifacts, decisions, checkpoints, and memory.",
    ),
    FeatureDefinition(
        "intelligence.decision_support",
        "Decision support",
        "Record options, evidence, assumptions, confidence, approval, and outcomes for project decisions.",
    ),
    FeatureDefinition(
        "intelligence.automatic_checkpoints",
        "Automatic project checkpoints",
        "Create resumable project checkpoints at approved workflow boundaries.",
    ),
    FeatureDefinition(
        "memory.provider.memo",
        "Memo integration",
        "Use Memo for compact coding-session continuity.",
    ),
    FeatureDefinition(
        "memory.provider.mem0",
        "Mem0 integration",
        "Use Mem0 for user-, agent-, project-, and session-scoped memory operations.",
    ),
    FeatureDefinition(
        "memory.provider.cognee",
        "Cognee integration",
        "Use Cognee to distill project information into durable connected knowledge.",
    ),
    FeatureDefinition(
        "memory.provider.graphiti",
        "Graphiti integration",
        "Use Graphiti for temporal entities, relationships, and provenance.",
    ),
    FeatureDefinition(
        "memory.provider.letta",
        "Letta integration",
        "Use Letta for stateful agent identity and long-running behavior.",
    ),
    FeatureDefinition(
        "memory.provider.hindsight",
        "Hindsight integration",
        "Use Hindsight for explicit reflection and experience-based learning.",
    ),
    FeatureDefinition(
        "memory.provider.openmemory",
        "OpenMemory portability",
        "Use the archived OpenMemory utility only for explicit session import or export.",
    ),
)


class FeatureChoiceStore:
    """Persistent user decisions for optional application capabilities."""

    def __init__(self, path: Path, definitions: tuple[FeatureDefinition, ...] = DEFAULT_FEATURES):
        if len({definition.id for definition in definitions}) != len(definitions):
            raise ValueError("Feature identifiers must be unique")
        path.parent.mkdir(parents=True, exist_ok=True)
        self._definitions = definitions
        self._by_id = {definition.id: definition for definition in definitions}
        self._lock = RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            existing = self._db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='feature_choices'"
            ).fetchone()
            if existing:
                columns = {row[1] for row in self._db.execute("PRAGMA table_info(feature_choices)")}
                if "scope_id" not in columns:
                    self._db.execute("ALTER TABLE feature_choices RENAME TO feature_choices_legacy")
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS feature_choices (
                    feature_id TEXT NOT NULL,
                    scope_id TEXT NOT NULL,
                    choice TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY(feature_id, scope_id)
                )"""
            )
            legacy = self._db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='feature_choices_legacy'"
            ).fetchone()
            if legacy:
                self._db.execute(
                    """INSERT OR IGNORE INTO feature_choices(feature_id,scope_id,choice,updated_at)
                       SELECT feature_id,'global',choice,updated_at FROM feature_choices_legacy"""
                )

    @staticmethod
    def project_scope(workspace: str | Path) -> str:
        resolved = str(Path(workspace).expanduser().resolve())
        return f"project:{sha256(resolved.encode('utf-8')).hexdigest()[:24]}"

    @classmethod
    def scope_id(cls, workspace: str | Path | None = None) -> str:
        return "global" if workspace is None else cls.project_scope(workspace)

    def definition(self, feature_id: str) -> FeatureDefinition:
        try:
            return self._by_id[feature_id]
        except KeyError as exc:
            raise KeyError(f"Unknown feature: {feature_id}") from exc

    def _stored_choice(self, feature_id: str, scope_id: str) -> FeatureChoice | None:
        with self._lock:
            row = self._db.execute(
                "SELECT choice FROM feature_choices WHERE feature_id = ? AND scope_id = ?",
                (feature_id, scope_id),
            ).fetchone()
        return FeatureChoice(row["choice"]) if row else None

    def choice(self, feature_id: str, *, workspace: str | Path | None = None) -> FeatureChoice:
        definition = self.definition(feature_id)
        if workspace is not None:
            project_choice = self._stored_choice(feature_id, self.project_scope(workspace))
            if project_choice is not None:
                return project_choice
        return self._stored_choice(feature_id, "global") or definition.default

    def set_choice(
        self,
        feature_id: str,
        choice: FeatureChoice | str,
        *,
        workspace: str | Path | None = None,
    ) -> FeatureChoice:
        self.definition(feature_id)
        resolved = FeatureChoice(choice)
        scope_id = self.scope_id(workspace)
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO feature_choices(feature_id,scope_id,choice,updated_at) VALUES(?,?,?,?)
                   ON CONFLICT(feature_id,scope_id)
                   DO UPDATE SET choice=excluded.choice, updated_at=excluded.updated_at""",
                (feature_id, scope_id, resolved.value, time()),
            )
        return resolved

    def require_enabled(self, feature_id: str, *, workspace: str | Path | None = None) -> None:
        choice = self.choice(feature_id, workspace=workspace)
        if choice != FeatureChoice.ENABLED:
            raise FeatureConsentRequired(feature_id, choice)

    def snapshot(self, *, workspace: str | Path | None = None) -> list[dict[str, str | bool]]:
        snapshot: list[dict[str, str | bool]] = []
        for definition in self._definitions:
            project_choice = (
                self._stored_choice(definition.id, self.project_scope(workspace))
                if workspace is not None
                else None
            )
            global_choice = self._stored_choice(definition.id, "global")
            effective = project_choice or global_choice or definition.default
            source = "project" if project_choice is not None else "global" if global_choice is not None else "default"
            snapshot.append({
                "id": definition.id,
                "name": definition.name,
                "description": definition.description,
                "choice": effective.value,
                "source": source,
                "overridden": project_choice is not None,
            })
        return snapshot
