from __future__ import annotations

import asyncio
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from aibrain.capabilities import Availability, CapabilityCatalog, DomainId
from aibrain.coding import (
    ChangeRisk,
    CommandPolicy,
    CommandApprovalRequiredError,
    CommandRequest,
    CommandRunner,
    DeliveryMode,
    GitWorkspaceManager,
    IsolationMode,
    PolicyVerdict,
    ReviewPolicy,
    ReaAdapter,
    ReverseEngineeringError,
    ReverseEngineeringTargetKind,
    SessionStatus,
    WorkspaceTrust,
    requires_review,
)
from aibrain.config import BrainConfig
from aibrain.events import EventType
from aibrain.feature_choices import FeatureChoice, FeatureChoiceStore, FeatureConsentRequired
from aibrain.memory_pipeline import (
    IntegrationMaturity,
    MemoryPipelineCatalog,
    MemoryProviderId,
    MemoryRole,
    PipelinePreset,
)
from aibrain.runtime import Brain
from aibrain.secret_store import SecretStore
from aibrain.security import redact_secrets, safe_path


class FakeSecretStore(SecretStore):
    def __init__(self):
        self.values = {}

    @property
    def backend(self):
        return "test_store"

    @property
    def available(self):
        return True

    def get(self, account):
        return self.values.get(account, "")

    def set(self, account, value):
        self.values[account] = value

    def delete(self, account):
        self.values.pop(account, None)


class MockOpenAIHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _authorized(self):
        return self.headers.get("Authorization") == "Bearer test-secret"

    def do_GET(self):
        if self.path != "/v1/models":
            self.send_error(404)
            return
        if not self._authorized():
            self.send_error(401)
            return
        payload = json.dumps({"data": [{"id": "test-model"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if self.path == "/v1/audio/speech" and self._authorized():
            length = int(self.headers.get("Content-Length", "0"))
            self.server.last_tts_request = json.loads(self.rfile.read(length))
            payload = b"RIFFmock-wave-audio"
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/v1/audio/transcriptions" and self._authorized():
            length = int(self.headers.get("Content-Length", "0"))
            self.server.last_audio_request = self.rfile.read(length)
            payload = json.dumps({"text": "transcribed voice message"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path != "/v1/chat/completions" or not self._authorized():
            self.send_error(401 if not self._authorized() else 404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        self.server.last_request = body
        if self.server.fail_chat:
            self.send_error(503)
            return
        chunks = [
            'data: {"choices":[{"delta":{"content":"real "}}]}\n\n',
            'data: {"choices":[{"delta":{"content":"answer"}}]}\n\n',
            "data: [DONE]\n\n",
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(chunk.encode())
            self.wfile.flush()


def collect(brain: Brain, text: str):
    async def run():
        return [event async for event in brain.stream(text)]
    return asyncio.run(run())


def collect_conversation(brain: Brain, text: str, conversation_id: str):
    async def run():
        return [event async for event in brain.stream(text, conversation_id)]
    return asyncio.run(run())


class BrainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.brain = Brain(BrainConfig(data_dir=self.root / "state", vault_path=self.root / "vault", allowed_roots=[self.root]))

    def tearDown(self):
        self.temp.cleanup()

    def test_chat_streams_and_records_metrics(self):
        events = collect(self.brain, "hello brain")
        self.assertEqual(events[0].type, EventType.TURN_STARTED)
        self.assertTrue(any(e.type == EventType.TOKEN for e in events))
        self.assertEqual(events[-1].type, EventType.DONE)
        self.assertEqual(self.brain.evaluation.summary()["turns"], 1)
        self.assertEqual(self.brain.evaluation.recent()[0]["intent"], "chat")

    def test_explicit_memory_round_trip(self):
        collect(self.brain, "remember that Atlas launches on Friday")
        events = collect(self.brain, "what do you remember about Atlas?")
        text = "".join(e.data.get("text", "") for e in events)
        self.assertIn("Atlas launches on Friday", text)
        self.assertEqual(len(list((self.root / "vault").glob("memory-*.md"))), 1)

    def test_file_tools_are_sandboxed(self):
        (self.root / "note.txt").write_text("needle here", encoding="utf-8")
        result = self.brain.tools.search("needle")
        self.assertIn("note.txt:1", result.content)
        with self.assertRaises(PermissionError):
            safe_path("/etc/passwd", [self.root])

    def test_secrets_are_redacted(self):
        self.assertNotIn("abc123", redact_secrets("api_key=abc123"))

    def test_only_coding_domain_is_available(self):
        domains = self.brain.capabilities.domains
        available = [domain.id for domain in domains if domain.availability == Availability.AVAILABLE]

        self.assertEqual(available, [DomainId.CODING])
        self.assertEqual(
            [domain.id for domain in domains],
            [DomainId.DAILY, DomainId.CODING, DomainId.REASONING, DomainId.SUBJECTS],
        )

    def test_capability_snapshot_is_api_safe(self):
        snapshot = self.brain.capabilities.snapshot()

        self.assertEqual(snapshot[1]["id"], "coding")
        self.assertEqual(snapshot[1]["availability"], "available")
        self.assertEqual(snapshot[1]["capabilities"][0]["id"], "assistant.chat")
        json.dumps(snapshot)

    def test_capability_catalog_rejects_unknown_domain(self):
        with self.assertRaisesRegex(KeyError, "Unknown product domain"):
            CapabilityCatalog.default().get("unknown")

    def test_coding_session_lifecycle_is_persistent_and_checked(self):
        session = self.brain.coding_sessions.create(
            "Add a safe coding-session engine",
            self.root,
            trust=WorkspaceTrust.TRUSTED,
        )
        self.assertEqual(session.status, SessionStatus.CREATED)
        self.assertEqual(session.isolation, IsolationMode.WORKTREE)
        self.assertEqual(session.review_policy, ReviewPolicy.RISK_BASED)
        self.assertEqual(session.delivery, DeliveryMode.LOCAL_CHANGES)
        self.assertEqual(self.brain.coding_sessions.get(session.id), session)

        session = self.brain.coding_sessions.transition(session.id, SessionStatus.PLANNING)
        session = self.brain.coding_sessions.transition(session.id, SessionStatus.READY)
        session = self.brain.coding_sessions.transition(session.id, SessionStatus.RUNNING)
        session = self.brain.coding_sessions.transition(session.id, SessionStatus.COMPLETED)
        self.assertEqual(session.status, SessionStatus.COMPLETED)
        with self.assertRaisesRegex(ValueError, "Invalid coding-session transition"):
            self.brain.coding_sessions.transition(session.id, SessionStatus.RUNNING)

    def test_coding_session_rejects_workspace_outside_approved_roots(self):
        with self.assertRaises(PermissionError):
            self.brain.coding_sessions.create("Inspect system files", "/etc")

    def test_failed_coding_session_requires_a_reason(self):
        session = self.brain.coding_sessions.create("Try a task", self.root)
        self.brain.coding_sessions.transition(session.id, SessionStatus.PLANNING)
        with self.assertRaisesRegex(ValueError, "require an error"):
            self.brain.coding_sessions.transition(session.id, SessionStatus.FAILED)

    def test_command_policy_allows_tests_only_in_trusted_workspaces(self):
        policy = CommandPolicy([self.root])
        untrusted = policy.assess(CommandRequest(("python3", "-m", "unittest"), self.root))
        trusted = policy.assess(
            CommandRequest(("python3", "-m", "unittest"), self.root, WorkspaceTrust.TRUSTED)
        )
        self.assertEqual(untrusted.verdict, PolicyVerdict.REQUIRE_APPROVAL)
        self.assertEqual(trusted.verdict, PolicyVerdict.ALLOW)

    def test_command_policy_denies_shells_and_external_working_directories(self):
        policy = CommandPolicy([self.root])
        shell = policy.assess(CommandRequest(("zsh", "-lc", "anything"), self.root, WorkspaceTrust.TRUSTED))
        external = policy.assess(CommandRequest(("git", "status"), Path("/etc"), WorkspaceTrust.TRUSTED))
        self.assertEqual(shell.verdict, PolicyVerdict.DENY)
        self.assertEqual(external.verdict, PolicyVerdict.DENY)

    def test_command_policy_allows_read_only_git_inspection(self):
        decision = self.brain.command_policy.assess(CommandRequest(("git", "diff", "--stat"), self.root))
        self.assertEqual(decision.verdict, PolicyVerdict.ALLOW)

        unsafe = self.brain.command_policy.assess(
            CommandRequest(("git", "diff", "--no-index", "/etc/passwd", "/etc/hosts"), self.root)
        )
        self.assertEqual(unsafe.verdict, PolicyVerdict.REQUIRE_APPROVAL)

    def test_command_runner_requires_approval_and_uses_no_shell(self):
        runner = CommandRunner(self.brain.command_policy, self.brain.feature_choices)
        request = CommandRequest((sys.executable, "-c", "print('bounded output')"), self.root)
        with self.assertRaises(CommandApprovalRequiredError):
            asyncio.run(runner.run(request))

        result = asyncio.run(runner.run(request, approved=True))
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.stdout.strip(), "bounded output")
        self.assertEqual(result.stderr, "")

    def test_command_runner_enforces_timeout(self):
        runner = CommandRunner(self.brain.command_policy, self.brain.feature_choices, timeout_seconds=0.05)
        request = CommandRequest((sys.executable, "-c", "import time; time.sleep(1)"), self.root)
        with self.assertRaisesRegex(TimeoutError, "exceeded"):
            asyncio.run(runner.run(request, approved=True))

    def test_review_and_github_delivery_are_independent_options(self):
        self.assertFalse(requires_review(ReviewPolicy.NONE, ChangeRisk.HIGH))
        self.assertFalse(requires_review(ReviewPolicy.RISK_BASED, ChangeRisk.LOW))
        self.assertTrue(requires_review(ReviewPolicy.RISK_BASED, ChangeRisk.MEDIUM))
        self.assertTrue(requires_review(ReviewPolicy.ALWAYS, ChangeRisk.LOW))

        session = self.brain.coding_sessions.create(
            "Prepare a local change without GitHub",
            self.root,
            review_policy=ReviewPolicy.NONE,
            delivery=DeliveryMode.LOCAL_CHANGES,
        )
        self.assertEqual(session.review_policy, ReviewPolicy.NONE)
        self.assertEqual(session.delivery, DeliveryMode.LOCAL_CHANGES)

    def test_git_projects_use_isolated_worktrees(self):
        project = self.root / "project"
        project.mkdir()
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        subprocess.run(["git", "config", "user.name", "AI Brain Tests"], cwd=project, check=True)
        subprocess.run(["git", "config", "user.email", "tests@example.invalid"], cwd=project, check=True)
        (project / "README.md").write_text("test repository\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=project, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=project, check=True)

        session = self.brain.coding_sessions.create("Isolate this change", project)
        manager = GitWorkspaceManager(project / ".aibrain" / "worktrees", [self.root])
        prepared = manager.prepare(session)

        self.assertEqual(prepared.isolation, IsolationMode.WORKTREE)
        self.assertTrue((prepared.path / "README.md").is_file())
        self.assertTrue(prepared.branch.startswith("aibrain/isolate-this-change-"))

    def test_non_git_projects_fall_back_to_direct_workspace(self):
        project = self.root / "plain-project"
        project.mkdir()
        session = self.brain.coding_sessions.create("Work without Git", project)

        prepared = self.brain.workspace_manager.prepare(session)

        self.assertEqual(prepared.path, project.resolve())
        self.assertEqual(prepared.isolation, IsolationMode.DIRECT)
        self.assertIsNone(prepared.repository_root)

    def test_optional_features_require_an_explicit_choice(self):
        self.assertEqual(
            self.brain.feature_choices.choice("coding.reverse_engineering"),
            FeatureChoice.ASK,
        )
        with self.assertRaisesRegex(FeatureConsentRequired, "requires a user choice"):
            self.brain.feature_choices.require_enabled("coding.reverse_engineering")

        self.brain.feature_choices.set_choice("coding.reverse_engineering", FeatureChoice.ENABLED)
        self.brain.feature_choices.require_enabled("coding.reverse_engineering")

        self.brain.feature_choices.set_choice("coding.reverse_engineering", FeatureChoice.DISABLED)
        with self.assertRaisesRegex(FeatureConsentRequired, "disabled by the user"):
            self.brain.feature_choices.require_enabled("coding.reverse_engineering")

    def test_command_features_are_blocked_until_chosen(self):
        request = CommandRequest(
            (sys.executable, "-m", "unittest"),
            self.root,
            WorkspaceTrust.TRUSTED,
        )
        with self.assertRaisesRegex(FeatureConsentRequired, "coding.run_tests"):
            asyncio.run(self.brain.command_runner.run(request))

    def test_worktree_preparation_is_blocked_until_chosen(self):
        session = self.brain.coding_sessions.create("Prepare isolated work", self.root)
        with self.assertRaisesRegex(FeatureConsentRequired, "coding.isolated_worktrees"):
            self.brain.prepare_coding_workspace(session.id)

    def test_read_only_repository_access_is_enabled_by_default(self):
        self.brain.feature_choices.require_enabled("coding.read_repository")

    def test_feature_choices_are_serializable_and_reject_unknown_features(self):
        snapshot = self.brain.feature_choices.snapshot()
        json.dumps(snapshot)
        self.assertEqual(snapshot[0]["id"], "coding.read_repository")
        with self.assertRaisesRegex(KeyError, "Unknown feature"):
            self.brain.feature_choices.set_choice("unknown.feature", FeatureChoice.ENABLED)

    def test_project_feature_choice_overrides_global_default(self):
        other_project = self.root / "other-project"
        other_project.mkdir()
        choices = self.brain.feature_choices
        choices.set_choice("coding.run_tests", FeatureChoice.ENABLED)
        choices.set_choice(
            "coding.run_tests",
            FeatureChoice.DISABLED,
            workspace=self.root,
        )

        self.assertEqual(
            choices.choice("coding.run_tests", workspace=self.root),
            FeatureChoice.DISABLED,
        )
        self.assertEqual(
            choices.choice("coding.run_tests", workspace=other_project),
            FeatureChoice.ENABLED,
        )
        item = next(
            item
            for item in choices.snapshot(workspace=self.root)
            if item["id"] == "coding.run_tests"
        )
        self.assertEqual(item["source"], "project")
        self.assertTrue(item["overridden"])

    def test_legacy_global_feature_choices_are_migrated(self):
        path = self.root / "legacy-preferences.db"
        db = sqlite3.connect(path)
        db.execute(
            "CREATE TABLE feature_choices(feature_id TEXT PRIMARY KEY, choice TEXT NOT NULL, updated_at REAL NOT NULL)"
        )
        db.execute(
            "INSERT INTO feature_choices VALUES(?,?,?)",
            ("coding.run_tests", "enabled", 1.0),
        )
        db.commit()
        db.close()

        migrated = FeatureChoiceStore(path)
        self.assertEqual(migrated.choice("coding.run_tests"), FeatureChoice.ENABLED)

    def test_rea_adapter_is_consent_gated_and_builds_structured_commands(self):
        target = self.root / "sample-electron-app"
        target.mkdir()
        adapter = ReaAdapter(
            self.brain.command_runner,
            self.brain.feature_choices,
            [self.root],
            executable="rea",
        )
        with self.assertRaisesRegex(FeatureConsentRequired, "coding.reverse_engineering"):
            asyncio.run(adapter.analyze(target, approved=True))

        self.brain.feature_choices.set_choice("coding.reverse_engineering", FeatureChoice.ENABLED)
        request = adapter.build_request(target, ReverseEngineeringTargetKind.JAVASCRIPT_APPLICATION)
        self.assertEqual(
            request.argv,
            ("rea", "analyze-javascript-application", str(target.resolve()), "--json"),
        )

    def test_rea_adapter_validates_json_results(self):
        self.assertEqual(ReaAdapter.parse_result('{"evidence": []}'), {"evidence": []})
        with self.assertRaisesRegex(ReverseEngineeringError, "invalid JSON"):
            ReaAdapter.parse_result("not-json")

    def test_memory_pipeline_keeps_provider_roles_distinct(self):
        catalog = MemoryPipelineCatalog(self.brain.feature_choices)
        core = catalog.plan(PipelinePreset.CODING_CORE, workspace=self.root)

        self.assertEqual(
            [item["id"] for item in core],
            ["builtin", "memo", "mem0", "cognee", "letta"],
        )
        self.assertEqual(core[0]["choice"], "enabled")
        self.assertTrue(all(item["choice"] == "ask" for item in core[1:]))
        self.assertEqual(
            catalog.provider(MemoryProviderId.COGNEE).role,
            MemoryRole.KNOWLEDGE_DISTILLATION,
        )

    def test_hindsight_and_graphiti_are_optional_presets(self):
        catalog = self.brain.memory_pipeline
        learning = [item["id"] for item in catalog.plan(PipelinePreset.CODING_WITH_LEARNING)]
        personal = [item["id"] for item in catalog.plan(PipelinePreset.PERSONAL_AGENT)]

        self.assertIn("hindsight", learning)
        self.assertNotIn("graphiti", learning)
        self.assertIn("graphiti", personal)

    def test_openmemory_is_explicitly_marked_archived(self):
        provider = self.brain.memory_pipeline.provider(MemoryProviderId.OPENMEMORY)
        self.assertEqual(provider.maturity, IntegrationMaturity.ARCHIVED_UPSTREAM)
        self.assertEqual(
            self.brain.feature_choices.choice("memory.provider.openmemory"),
            FeatureChoice.ASK,
        )


class ProviderIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockOpenAIHandler)
        self.server.fail_chat = False
        self.server.last_request = None
        self.server.last_audio_request = None
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.brain = Brain(BrainConfig(data_dir=self.root / "state", vault_path=self.root / "vault", allowed_roots=[self.root]))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def test_validates_activates_and_streams_real_provider(self):
        status = asyncio.run(self.brain.configure_provider(self.base_url, "test-model", "test-secret"))
        self.assertEqual(status["validation"]["status"], "connected")
        self.assertTrue(status["validation"]["model_available"])

        events = collect(self.brain, "hello endpoint")
        text = "".join(event.data.get("text", "") for event in events if event.type == EventType.TOKEN)
        self.assertEqual(text, "real answer")
        self.assertEqual(events[-1].data["provider"], "openai_compatible")
        self.assertEqual(self.brain.provider_status()["active"], "openai_compatible")
        self.assertEqual(self.server.last_request["model"], "test-model")
        self.assertEqual(self.server.last_request["messages"][-1]["content"], "hello endpoint")

    def test_conversation_history_reaches_next_model_turn_and_can_reset(self):
        asyncio.run(self.brain.configure_provider(self.base_url, "test-model", "test-secret"))
        collect_conversation(self.brain, "My name is Ada", "conversation-a")
        collect_conversation(self.brain, "What is my name?", "conversation-a")

        messages = self.server.last_request["messages"]
        self.assertEqual(
            [(message["role"], message["content"]) for message in messages[1:]],
            [
                ("user", "My name is Ada"),
                ("assistant", "real answer"),
                ("user", "What is my name?"),
            ],
        )

        self.brain.reset_conversation("conversation-a")
        collect_conversation(self.brain, "Do you know my name?", "conversation-a")
        self.assertEqual(len(self.server.last_request["messages"]), 2)

    def test_conversations_are_isolated(self):
        asyncio.run(self.brain.configure_provider(self.base_url, "test-model", "test-secret"))
        collect_conversation(self.brain, "Private context", "conversation-a")
        collect_conversation(self.brain, "Hello", "conversation-b")
        contents = [message["content"] for message in self.server.last_request["messages"]]
        self.assertNotIn("Private context", contents)

    def test_openai_compatible_voice_transcription(self):
        status = asyncio.run(self.brain.configure_speech_provider(self.base_url, "whisper-1", "test-secret"))
        self.assertTrue(status["configured"])
        self.assertEqual(status["validation"]["status"], "connected")

        text = asyncio.run(self.brain.transcribe(b"fake-webm-audio", "audio/webm"))
        self.assertEqual(text, "transcribed voice message")
        self.assertIn(b'name="model"', self.server.last_audio_request)
        self.assertIn(b"whisper-1", self.server.last_audio_request)
        self.assertIn(b"fake-webm-audio", self.server.last_audio_request)

    def test_openai_compatible_voice_synthesis(self):
        from aibrain.providers import OpenAICompatibleTTSProvider

        provider = OpenAICompatibleTTSProvider(self.base_url, "test-model", "bm_george", "test-secret")
        audio, content_type = asyncio.run(provider.synthesize("Systems ready", .96))
        self.assertEqual(content_type, "audio/wav")
        self.assertTrue(audio.startswith(b"RIFF"))
        self.assertEqual(self.server.last_tts_request["voice"], "bm_george")
        self.assertEqual(self.server.last_tts_request["speed"], .96)

    def test_chat_can_reuse_same_endpoint_voice_credential(self):
        asyncio.run(self.brain.configure_speech_provider(self.base_url, "whisper-1", "test-secret"))
        status = asyncio.run(self.brain.configure_provider(self.base_url, "test-model"))
        self.assertEqual(status["validation"]["status"], "connected")
        self.assertEqual(status["preferred"], "openai_compatible")

    def test_provider_connection_and_key_can_persist_securely(self):
        secrets = FakeSecretStore()
        config = BrainConfig(
            data_dir=self.root / "persistent-state",
            vault_path=self.root / "persistent-vault",
            allowed_roots=[self.root],
        )
        brain = Brain(config, secret_store=secrets)
        status = asyncio.run(
            brain.configure_provider(
                self.base_url,
                "test-model",
                "test-secret",
                persist_settings=True,
                remember_key=True,
            )
        )
        self.assertTrue(status["credential_persisted"])
        self.assertEqual(status["secret_storage"]["backend"], "test_store")
        settings_text = (config.data_dir / "settings.json").read_text(encoding="utf-8")
        self.assertNotIn("test-secret", settings_text)

        restored = Brain(config, secret_store=secrets)
        self.assertEqual(restored.provider_status()["preferred"], "openai_compatible")
        self.assertTrue(restored.provider_status()["credential_persisted"])

    def test_failed_real_chat_falls_back_to_demo(self):
        asyncio.run(self.brain.configure_provider(self.base_url, "test-model", "test-secret"))
        self.server.fail_chat = True

        events = collect(self.brain, "fallback please")
        text = "".join(event.data.get("text", "") for event in events)
        self.assertIn("I heard", text)
        self.assertEqual(events[-1].data["provider"], "demo")
        status = self.brain.provider_status()
        self.assertEqual(status["active"], "demo")
        self.assertIn("openai_compatible", status["last_error"])

    def test_validation_rejects_bad_credentials_without_activation(self):
        with self.assertRaisesRegex(ValueError, "Authentication failed"):
            asyncio.run(self.brain.configure_provider(self.base_url, "test-model", "wrong-secret"))
        self.assertEqual(self.brain.registry.names, ["demo"])

    def test_chat_provider_rejects_transcription_model(self):
        with self.assertRaisesRegex(ValueError, "voice transcription model"):
            asyncio.run(self.brain.configure_provider(self.base_url, "whisper-large-v3-turbo", "test-secret"))

    def test_endpoint_rejects_credentials_in_url(self):
        with self.assertRaisesRegex(ValueError, "credentials"):
            asyncio.run(self.brain.configure_provider("https://user:secret@example.com/v1", "test-model"))

    def test_invalid_config_does_not_expose_url_credentials(self):
        brain = Brain(BrainConfig(
            data_dir=self.root / "invalid-state",
            vault_path=self.root / "invalid-vault",
            allowed_roots=[self.root],
            model_base_url="https://user:secret@example.com/v1",
            model_name="test-model",
        ))
        self.assertEqual(brain.registry.names, ["demo"])
        self.assertEqual(brain.provider_status()["endpoint"], "")
        self.assertEqual(brain.provider_status()["validation"]["status"], "error")


if __name__ == "__main__":
    unittest.main()
