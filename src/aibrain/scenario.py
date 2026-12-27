from __future__ import annotations

import asyncio
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from types import SimpleNamespace

from .coding import (
    ChangeRisk,
    CommandRequest,
    DeliveryMode,
    IsolationMode,
    ReaAdapter,
    ReviewPolicy,
    SessionStatus,
    WorkspaceTrust,
    requires_review,
)
from .config import BrainConfig
from .feature_choices import FeatureChoice
from .runtime import Brain


@dataclass(frozen=True, slots=True)
class ScenarioCheck:
    area: str
    result: str
    detail: str


class _ScenarioReaRunner:
    """Deterministic REA boundary double; the real adapter still builds the request."""

    def __init__(self) -> None:
        self.last_request: CommandRequest | None = None

    async def run(self, request: CommandRequest, *, approved: bool = False) -> SimpleNamespace:
        if not approved:
            raise PermissionError("Scenario REA execution requires approval")
        self.last_request = request
        return SimpleNamespace(
            exit_code=0,
            stdout='{"framework":"sample-web","entrypoints":["app.py"],"risk":"low"}',
            stderr="",
        )


async def _events(brain: Brain, text: str) -> list[dict[str, object]]:
    return [event.as_dict() async for event in brain.stream(text, "complex-scenario")]


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )


def run_complex_coding_scenario() -> dict[str, object]:
    """Exercise the coding brain as one realistic, isolated workflow."""
    checks: list[ScenarioCheck] = []
    with tempfile.TemporaryDirectory(prefix="aibrain-scenario-", ignore_cleanup_errors=True) as temporary:
        root = Path(temporary).resolve()
        project = root / "sample-web"
        project.mkdir()
        (project / "app.py").write_text(
            'FEATURE_FLAG = "safe-checkout"\n\ndef checkout_total(items):\n    return sum(items)\n',
            encoding="utf-8",
        )
        (project / "test_app.py").write_text(
            "import unittest\nfrom app import checkout_total\n\n"
            "class CheckoutTests(unittest.TestCase):\n"
            "    def test_total(self):\n        self.assertEqual(checkout_total([4, 6]), 10)\n",
            encoding="utf-8",
        )
        _git("init", "-q", cwd=project)
        _git("add", ".", cwd=project)
        _git("-c", "user.name=AI Brain Scenario", "-c", "user.email=scenario@example.invalid", "commit", "-qm", "fixture", cwd=project)

        config = BrainConfig(
            data_dir=root / "state",
            vault_path=root / "vault",
            allowed_roots=[root],
        )
        brain = Brain(config)

        domains = {item["id"]: item for item in brain.capabilities.snapshot()}
        assert domains["coding"]["availability"] == "available"
        assert all(domains[name]["availability"] == "in_development" for name in ("day_to_day", "reasoning", "subjects"))
        checks.append(ScenarioCheck("Capability routing", "PASS", "Coding is active; unfinished domains stay unavailable"))

        choices = {
            "coding.isolated_worktrees": FeatureChoice.ENABLED,
            "coding.reverse_engineering": FeatureChoice.ENABLED,
            "memory.session_continuity": FeatureChoice.ENABLED,
            "memory.provider.memo": FeatureChoice.ENABLED,
            "memory.provider.mem0": FeatureChoice.ENABLED,
            "memory.provider.cognee": FeatureChoice.ENABLED,
            "memory.provider.letta": FeatureChoice.ENABLED,
            "memory.provider.graphiti": FeatureChoice.ENABLED,
            "memory.provider.hindsight": FeatureChoice.ENABLED,
            "memory.provider.openmemory": FeatureChoice.ENABLED,
        }
        for feature_id, choice in choices.items():
            brain.feature_choices.set_choice(feature_id, choice, workspace=project)
        brain.feature_choices.set_choice("coding.run_tests", FeatureChoice.ENABLED)
        brain.feature_choices.set_choice("coding.github_pull_request", FeatureChoice.DISABLED, workspace=project)
        checks.append(ScenarioCheck("Consent controls", "PASS", "Project permissions enabled selectively; GitHub delivery remains disabled"))

        memory = brain.memory.save(
            "The sample checkout must preserve safe-checkout behavior and use local delivery without a pull request.",
            title="Checkout delivery decision",
            source="complex_scenario",
        )
        assert memory is not None
        assert brain.memory.search("safe-checkout")
        pipeline = brain.memory_pipeline.plan("coding_core", workspace=project)
        assert all(item["choice"] == "enabled" for item in pipeline)
        checks.append(ScenarioCheck("Memory pipeline", "PASS", "Durable memory plus Memo, Mem0, Cognee, and Letta resolved as enabled"))

        state = brain.stateful_memory
        preference = state.remember(
            "mem0", "User prefers dark mode", user_id="alice", project_id="sample-web",
            agent_id="coder", session_id="conversation-1", kind="preference",
        )
        assert state.search("dark mode", user_id="alice", provider="mem0")
        assert not state.search("dark mode", user_id="bob", provider="mem0")
        try:
            state.get(preference.id, user_id="bob")
        except KeyError:
            pass
        else:
            raise AssertionError("Mem0 user isolation was bypassed")
        updated = state.update(preference.id, "User prefers light mode", user_id="alice")
        assert updated.metadata["history"][0]["content"] == "User prefers dark mode"
        state.forget(preference.id, user_id="alice")
        assert not state.search("light mode", user_id="alice", provider="mem0")
        checks.append(ScenarioCheck("Mem0 scoped lifecycle", "PASS", "Add, search, user isolation, update history, and forget behaved correctly"))

        checkpoint = state.remember(
            "memo", "Resume by fixing the checkout rounding regression", user_id="alice",
            project_id="sample-web", agent_id="coder", session_id="coding-session-1",
            kind="checkpoint", metadata={"next_step": "run checkout tests"},
        )
        resumed = state.search(
            "checkout rounding", user_id="alice", provider="memo",
            project_id="sample-web", agent_id="coder",
        )
        assert resumed and resumed[0].id == checkpoint.id
        checks.append(ScenarioCheck("Memo cross-session resume", "PASS", "A project checkpoint was recalled without depending on the original session id"))

        session_knowledge = state.remember(
            "cognee", "Checkout totals use banker rounding", user_id="alice",
            project_id="sample-web", agent_id="coder", session_id="research-1",
            kind="session_knowledge",
        )
        promoted = state.remember(
            "cognee", "Checkout totals use banker rounding", user_id="alice",
            project_id="sample-web", agent_id="coder", kind="knowledge",
            metadata={"promoted_from": session_knowledge.id},
        )
        assert state.search("banker rounding", user_id="alice", provider="cognee", project_id="sample-web")[0].id == promoted.id
        checks.append(ScenarioCheck("Cognee knowledge promotion", "PASS", "Session research became durable project knowledge with its source retained"))

        old_owner = state.remember(
            "graphiti", "Alice owns the checkout API", user_id="alice", project_id="sample-web",
            agent_id="coder", kind="relationship", valid_from="2026-01-01T00:00:00+00:00",
            fact_key="checkout-api-owner", metadata={"source": "architecture-note-1"},
        )
        new_owner = state.remember(
            "graphiti", "Bob owns the checkout API", user_id="alice", project_id="sample-web",
            agent_id="coder", kind="relationship", valid_from="2026-06-01T00:00:00+00:00",
            fact_key="checkout-api-owner", metadata={"source": "architecture-note-2"},
        )
        current_owner = state.search("owns checkout API", user_id="alice", provider="graphiti", project_id="sample-web")
        ownership_history = state.search("owns checkout API", user_id="alice", provider="graphiti", project_id="sample-web", include_history=True)
        assert [item.id for item in current_owner] == [new_owner.id]
        assert {item.id for item in ownership_history} == {old_owner.id, new_owner.id}
        assert next(item for item in ownership_history if item.id == old_owner.id).valid_to == "2026-06-01T00:00:00+00:00"
        checks.append(ScenarioCheck("Graphiti temporal truth", "PASS", "Current ownership superseded the old fact while provenance and validity history remained queryable"))

        identity = state.remember(
            "letta", "Agent uses concise plans and verifies changes", user_id="alice",
            project_id="sample-web", agent_id="coder", session_id="conversation-1", kind="agent_state",
        )
        same_agent = state.search("concise plans", user_id="alice", provider="letta", project_id="sample-web", agent_id="coder")
        other_agent = state.search("concise plans", user_id="alice", provider="letta", project_id="sample-web", agent_id="reviewer")
        assert same_agent and same_agent[0].id == identity.id and not other_agent
        checks.append(ScenarioCheck("Letta persistent identity", "PASS", "Agent state crossed conversation boundaries but did not leak to another agent"))

        decision = state.remember(
            "hindsight", "Decision: add boundary tests before refactoring", user_id="alice",
            project_id="sample-web", agent_id="coder", kind="decision",
        )
        experience = state.remember(
            "hindsight", "Experience: boundary tests caught a rounding regression", user_id="alice",
            project_id="sample-web", agent_id="coder", kind="experience",
        )
        reflection = state.reflect(user_id="alice", project_id="sample-web", agent_id="coder")
        assert reflection.kind == "reflection"
        assert {decision.id, experience.id}.issubset(set(reflection.metadata["source_ids"]))
        checks.append(ScenarioCheck("Hindsight reflection", "PASS", "Decisions and experiences produced a traceable reflection with source memory ids"))

        portable = state.remember(
            "openmemory", "Portable preference: explain risky commands", user_id="alice",
            project_id="sample-web", agent_id="coder", kind="preference",
        )
        exported = state.export_namespace(user_id="alice", project_id="sample-web", agent_id="coder")
        imported = state.import_namespace(exported, user_id="alice-portable", project_id="sample-web-copy", agent_id="coder-copy")
        imported_match = state.search("risky commands", user_id="alice-portable", provider="openmemory", project_id="sample-web-copy", agent_id="coder-copy")
        assert imported and imported_match
        assert any(item.metadata.get("source_id") == portable.id for item in imported_match)
        checks.append(ScenarioCheck("OpenMemory portability", "PASS", "A scoped export imported into a new namespace with source provenance"))

        session = brain.coding_sessions.create(
            "Inspect the checkout implementation, validate its tests, and preserve the existing feature flag.",
            project,
            title="Validate checkout safely",
            trust=WorkspaceTrust.TRUSTED,
            isolation=IsolationMode.WORKTREE,
            review_policy=ReviewPolicy.NONE,
            delivery=DeliveryMode.LOCAL_CHANGES,
        )
        brain.coding_sessions.transition(session.id, SessionStatus.PLANNING)
        brain.coding_sessions.transition(session.id, SessionStatus.READY)
        brain.coding_sessions.transition(session.id, SessionStatus.RUNNING)
        prepared = brain.prepare_coding_workspace(session.id)
        assert prepared.isolation == IsolationMode.WORKTREE and prepared.branch.startswith("aibrain/")
        assert not requires_review(ReviewPolicy.NONE, ChangeRisk.HIGH)
        checks.append(ScenarioCheck("Coding session", "PASS", f"Isolated worktree created on {prepared.branch}; review and PR are optional"))

        search = brain.tools.search("FEATURE_FLAG")
        assert "app.py" in search.content
        test_result = asyncio.run(brain.command_runner.run(CommandRequest(
            (sys.executable, "-m", "unittest", "discover", "-s", "."),
            prepared.path,
            WorkspaceTrust.TRUSTED,
        )))
        assert test_result.exit_code == 0 and "OK" in test_result.stderr
        checks.append(ScenarioCheck("Tools and command policy", "PASS", "Repository search succeeded and trusted tests passed without a shell"))

        rea_runner = _ScenarioReaRunner()
        rea = ReaAdapter(rea_runner, brain.feature_choices, [root], executable="rea-scenario")
        analysis = asyncio.run(rea.analyze(project, approved=True))
        assert analysis["framework"] == "sample-web"
        assert rea_runner.last_request and rea_runner.last_request.argv[-1] == "--json"
        checks.append(ScenarioCheck("Reverse engineering", "PASS", "Consent-gated REA JSON boundary built and parsed correctly"))

        recall_events = asyncio.run(_events(brain, "recall safe-checkout"))
        search_events = asyncio.run(_events(brain, "search files for FEATURE_FLAG"))
        chat_events = asyncio.run(_events(brain, "How should we deliver this checkout change?"))
        assert any(event["type"] == "context.ready" and event["data"]["count"] for event in recall_events)
        assert any(event["type"] == "tool.result" for event in search_events)
        assert any(event["type"] == "response.delta" for event in chat_events)
        assert brain.evaluation.summary()["turns"] == 3
        checks.append(ScenarioCheck("Orchestration", "PASS", "Recall, file-tool routing, contextual chat, streaming, and telemetry all completed"))

        brain.coding_sessions.transition(session.id, SessionStatus.COMPLETED)
        restarted = Brain(config)
        assert restarted.coding_sessions.get(session.id).status == SessionStatus.COMPLETED
        assert restarted.memory.search("safe-checkout")
        assert restarted.feature_choices.choice("coding.github_pull_request", workspace=project) == FeatureChoice.DISABLED
        assert restarted.stateful_memory.search("checkout rounding", user_id="alice", provider="memo", project_id="sample-web")
        assert restarted.stateful_memory.search("Bob owns", user_id="alice", provider="graphiti", project_id="sample-web")
        checks.append(ScenarioCheck("Restart continuity", "PASS", "Sessions, choices, durable memories, agent state, and current temporal facts survived restart"))

    return {
        "scenario": "Complex coding and stateful memory behavior",
        "status": "PASS",
        "checks_passed": len(checks),
        "checks": [asdict(check) for check in checks],
    }
