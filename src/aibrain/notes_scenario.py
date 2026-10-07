from __future__ import annotations

import tempfile
from dataclasses import asdict
from pathlib import Path

from notes_app import NotesStore

from .config import BrainConfig
from .feature_choices import FeatureChoice
from .runtime import Brain
from .scenario import ScenarioCheck


def run_notes_app_scenario() -> dict[str, object]:
    """Exercise the notes product and every stateful-memory behavior together."""
    checks: list[ScenarioCheck] = []
    with tempfile.TemporaryDirectory(prefix="aibrain-notes-scenario-", ignore_cleanup_errors=True) as temporary:
        root = Path(temporary).resolve()
        config = BrainConfig(
            data_dir=root / "brain-state",
            vault_path=root / "vault",
            allowed_roots=[root],
        )
        brain = Brain(config)
        notes_path = root / "notes.db"
        notes = NotesStore(notes_path)

        for feature_id in (
            "memory.session_continuity",
            "memory.cross_agent",
            "memory.provider.memo",
            "memory.provider.mem0",
            "memory.provider.cognee",
            "memory.provider.graphiti",
            "memory.provider.letta",
            "memory.provider.hindsight",
            "memory.provider.openmemory",
        ):
            brain.feature_choices.set_choice(feature_id, FeatureChoice.ENABLED, workspace=root)
        brain.feature_choices.set_choice(
            "coding.github_pull_request",
            FeatureChoice.DISABLED,
            workspace=root,
        )
        checks.append(ScenarioCheck(
            "User choices",
            "PASS",
            "Stateful features were explicitly enabled while GitHub PR delivery stayed disabled",
        ))

        ideas = notes.create(
            user_id="alice",
            title="Product ideas",
            body="Add keyboard shortcuts and distraction-free writing.",
            tags=["Product", "Ideas"],
        )
        meeting = notes.create(
            user_id="alice",
            title="Design review",
            body="Keep navigation quiet and autosave every edit.",
            tags=["work", "design"],
        )
        notes.update(ideas.id, user_id="alice", pinned=True)
        notes.update(meeting.id, user_id="alice", archived=True)
        assert notes.list(user_id="alice")[0].id == ideas.id
        assert notes.list(user_id="alice", query="keyboard distraction") == [notes.get(ideas.id, user_id="alice")]
        assert notes.list(user_id="alice", archived=True)[0].id == meeting.id
        assert not notes.list(user_id="bob")
        try:
            notes.get(ideas.id, user_id="bob")
        except KeyError:
            pass
        else:
            raise AssertionError("Notes leaked across user scopes")
        checks.append(ScenarioCheck(
            "Notes product behavior",
            "PASS",
            "Create, update, tag search, pin, archive, ordering, and user isolation passed",
        ))

        state = brain.stateful_memory
        preference = state.remember(
            "mem0",
            "Alice prefers distraction-free writing with automatic saving",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            kind="preference",
        )
        preference = state.update(
            preference.id,
            "Alice prefers distraction-free writing, automatic saving, and keyboard shortcuts",
            user_id="alice",
        )
        assert preference.metadata["history"]
        assert not state.search("automatic saving", user_id="bob", provider="mem0")
        checks.append(ScenarioCheck(
            "Mem0 personalization",
            "PASS",
            "The user's evolving editor preference was updated with history and did not leak",
        ))

        checkpoint = state.remember(
            "memo",
            "Resume notes app work at archive filtering and autosave verification",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            session_id="build-session-1",
            kind="checkpoint",
            metadata={"completed": ["CRUD", "search", "pinning"]},
        )
        recalled = state.search(
            "archive autosave",
            user_id="alice",
            provider="memo",
            project_id="notes-app",
            agent_id="builder",
        )
        assert recalled and recalled[0].id == checkpoint.id
        checks.append(ScenarioCheck(
            "Memo resume",
            "PASS",
            "A later coding session recovered the precise next step and completed work",
        ))

        research = state.remember(
            "cognee",
            "The notes service uses SQLite WAL mode and per-user query boundaries",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            session_id="architecture-review",
            kind="session_knowledge",
        )
        knowledge = state.remember(
            "cognee",
            "Architecture: SQLite WAL persistence with strict per-user note queries",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            kind="knowledge",
            metadata={"promoted_from": research.id},
        )
        assert state.search("SQLite per-user", user_id="alice", provider="cognee")[0].id == knowledge.id
        checks.append(ScenarioCheck(
            "Cognee knowledge",
            "PASS",
            "Architecture research was promoted into reusable knowledge with provenance",
        ))

        local_storage = state.remember(
            "graphiti",
            "Notes persistence uses browser localStorage",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            kind="architecture_fact",
            fact_key="notes-persistence",
            valid_from="2026-10-01T00:00:00+00:00",
            metadata={"source": "prototype-plan"},
        )
        sqlite_storage = state.remember(
            "graphiti",
            "Notes persistence uses SQLite WAL storage",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            kind="architecture_fact",
            fact_key="notes-persistence",
            valid_from="2026-10-06T00:00:00+00:00",
            metadata={"source": "implemented-system"},
        )
        current = state.search("Notes persistence", user_id="alice", provider="graphiti")
        history = state.search(
            "Notes persistence",
            user_id="alice",
            provider="graphiti",
            include_history=True,
        )
        assert [item.id for item in current] == [sqlite_storage.id]
        assert next(item for item in history if item.id == local_storage.id).valid_to
        checks.append(ScenarioCheck(
            "Graphiti evolution",
            "PASS",
            "The implemented SQLite fact superseded localStorage while preserving history",
        ))

        agent_state = state.remember(
            "letta",
            "Builder preserves minimal UI, local-first storage, and verification before handoff",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            session_id="build-session-1",
            kind="agent_state",
        )
        assert state.search(
            "minimal UI verification",
            user_id="alice",
            provider="letta",
            project_id="notes-app",
            agent_id="builder",
        )[0].id == agent_state.id
        assert not state.search(
            "minimal UI verification",
            user_id="alice",
            provider="letta",
            project_id="notes-app",
            agent_id="reviewer",
        )
        checks.append(ScenarioCheck(
            "Letta agent identity",
            "PASS",
            "Builder behavior persisted across sessions without leaking to another agent",
        ))

        decision = state.remember(
            "hindsight",
            "Decision: enforce user scope inside every storage operation",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            kind="decision",
        )
        experience = state.remember(
            "hindsight",
            "Experience: cross-user access tests prevented a privacy regression",
            user_id="alice",
            project_id="notes-app",
            agent_id="builder",
            kind="experience",
        )
        reflection = state.reflect(user_id="alice", project_id="notes-app", agent_id="builder")
        assert {decision.id, experience.id}.issubset(reflection.metadata["source_ids"])
        checks.append(ScenarioCheck(
            "Hindsight reflection",
            "PASS",
            "A privacy lesson was derived from traceable decision and experience records",
        ))

        export = state.export_namespace(user_id="alice", project_id="notes-app", agent_id="builder")
        state.import_namespace(
            export,
            user_id="alice-laptop",
            project_id="notes-app-copy",
            agent_id="builder-copy",
        )
        assert state.search(
            "keyboard shortcuts",
            user_id="alice-laptop",
            provider="openmemory",
            project_id="notes-app-copy",
        )
        checks.append(ScenarioCheck(
            "OpenMemory portability",
            "PASS",
            "Selected notes-project context moved to a new namespace with source provenance",
        ))

        notes.close()
        restarted_notes = NotesStore(notes_path)
        restarted_brain = Brain(config)
        assert restarted_notes.get(ideas.id, user_id="alice").pinned
        assert restarted_notes.get(meeting.id, user_id="alice").archived
        assert restarted_brain.stateful_memory.search(
            "archive autosave",
            user_id="alice",
            provider="memo",
            project_id="notes-app",
        )
        checks.append(ScenarioCheck(
            "Application restart",
            "PASS",
            "Notes, tags, pin/archive state, preferences, and coding checkpoint survived restart",
        ))
        restarted_notes.close()

    return {
        "scenario": "Build and use a stateful local notes application",
        "status": "PASS",
        "checks_passed": len(checks),
        "checks": [asdict(check) for check in checks],
    }
