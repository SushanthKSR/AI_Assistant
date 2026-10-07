from __future__ import annotations

from collections.abc import AsyncIterator
from threading import Lock

from .capabilities import CapabilityCatalog
from .coding import (
    CodingSessionStore,
    CommandPolicy,
    CommandRunner,
    GitWorkspaceManager,
    IsolationMode,
    PreparedWorkspace,
    ReaAdapter,
)
from .config import BrainConfig
from .evaluation import EvaluationStore
from .events import Event
from .feature_choices import FeatureChoiceStore
from .memory import MemoryStore
from .memory_pipeline import MemoryPipelineCatalog
from .native_integrations import NativeIntegrationCatalog
from .orchestrator import Orchestrator
from .providers import DemoLLMProvider, OpenAICompatibleProvider, OpenAICompatibleTranscriptionProvider, OpenAICompatibleTTSProvider, ProviderValidationError
from .project_intelligence import ProjectIntelligenceKernel
from .registry import ProviderRegistry
from .secret_store import SecretStore, SecretStoreError, system_secret_store
from .settings import SettingsStore
from .stateful_memory import StatefulMemoryStore
from .tools import FileTools


class Brain:
    def __init__(self, config: BrainConfig, *, secret_store: SecretStore | None = None):
        self.config = config
        config.ensure_dirs()
        self.settings = SettingsStore(config.data_dir / "settings.json")
        self.secret_store = secret_store or system_secret_store()
        saved_llm = self.settings.section("llm")
        saved_speech = self.settings.section("stt")
        saved_tts = self.settings.section("tts")
        if saved_llm.get("active") and saved_llm.get("base_url") and saved_llm.get("model"):
            config.model_base_url = str(saved_llm["base_url"])
            config.model_name = str(saved_llm["model"])
        if saved_speech.get("active") and saved_speech.get("base_url") and saved_speech.get("model"):
            config.speech_base_url = str(saved_speech["base_url"])
            config.speech_model = str(saved_speech["model"])
        stored_model_key = self.secret_store.get("llm") if saved_llm.get("credential_stored") else ""
        stored_speech_key = self.secret_store.get("stt") if saved_speech.get("credential_stored") else ""
        self.capabilities = CapabilityCatalog.default()
        self.coding_sessions = CodingSessionStore(config.data_dir / "coding.db", config.allowed_roots)
        self.command_policy = CommandPolicy(config.allowed_roots)
        self.feature_choices = FeatureChoiceStore(config.data_dir / "preferences.db")
        self.memory_pipeline = MemoryPipelineCatalog(self.feature_choices)
        self.native_integrations = NativeIntegrationCatalog(config.data_dir)
        self.command_runner = CommandRunner(self.command_policy, self.feature_choices)
        self.workspace_manager = GitWorkspaceManager(config.data_dir / "worktrees", config.allowed_roots)
        self.reverse_engineering = ReaAdapter(
            self.command_runner,
            self.feature_choices,
            config.allowed_roots,
        )
        self.memory = MemoryStore(config.data_dir / "brain.db", config.vault_path)
        self.stateful_memory = StatefulMemoryStore(config.data_dir / "stateful_memory.db")
        self.project_intelligence = ProjectIntelligenceKernel(
            config.data_dir / "project_intelligence.db",
            self.stateful_memory,
        )
        self.evaluation = EvaluationStore(config.data_dir / "evaluation.db")
        self.registry = ProviderRegistry()
        initial_validation: dict[str, object] = {
            "status": "unvalidated" if config.model_base_url else "demo",
            "message": "Run a connection check before relying on this endpoint" if config.model_base_url else "Deterministic fallback is active",
        }
        if config.model_base_url:
            try:
                self.registry.register_llm(
                    OpenAICompatibleProvider(
                        config.model_base_url,
                        config.model_name,
                        stored_model_key or config.api_key,
                    ),
                    primary=True,
                )
            except ProviderValidationError as exc:
                initial_validation = {"status": "error", "message": str(exc)}
        self.registry.register_llm(DemoLLMProvider())
        self.tools = FileTools(config.allowed_roots)
        self.orchestrator = Orchestrator(config, self.registry, self.memory, self.tools, self.evaluation)
        self.provider_validation = initial_validation
        self._runtime_api_key_configured = bool(stored_model_key or config.api_key)
        self._model_credential_persisted = bool(stored_model_key)
        self._model_api_key = stored_model_key or config.api_key
        self.speech_provider: OpenAICompatibleTranscriptionProvider | None = None
        self.speech_validation: dict[str, object] = {"status": "not_configured", "message": "Browser speech recognition will be used when available"}
        self._runtime_speech_key_configured = bool(stored_speech_key or config.speech_api_key)
        self._speech_credential_persisted = bool(stored_speech_key)
        self._speech_api_key = stored_speech_key or config.speech_api_key
        if config.speech_base_url:
            try:
                self.speech_provider = OpenAICompatibleTranscriptionProvider(
                    config.speech_base_url,
                    config.speech_model,
                    stored_speech_key or config.speech_api_key,
                )
                self.speech_validation = {"status": "unvalidated", "message": "Test the transcription endpoint before relying on it"}
            except ProviderValidationError as exc:
                self.speech_validation = {"status": "error", "message": str(exc)}
        self.tts_endpoint = str(saved_tts.get("base_url", "http://127.0.0.1:7860/v1"))
        self.tts_model = str(saved_tts.get("model", "kokoro"))
        self.tts_voice = str(saved_tts.get("voice", "bm_george"))
        self.tts_provider: OpenAICompatibleTTSProvider | None = None
        self.tts_validation: dict[str, object] = {
            "status": "not_connected",
            "message": "Start a local Kokoro server, then connect it here",
        }
        if saved_tts.get("active"):
            try:
                self.tts_provider = OpenAICompatibleTTSProvider(
                    self.tts_endpoint,
                    self.tts_model,
                    self.tts_voice,
                )
                self.tts_validation = {"status": "unvalidated", "message": "Saved local Kokoro voice is ready to test"}
            except ProviderValidationError as exc:
                self.tts_validation = {"status": "error", "message": str(exc)}
        self._conversations: dict[str, list[dict[str, str]]] = {}
        self._conversation_lock = Lock()

    @classmethod
    def from_config(cls, path: str | None = None) -> "Brain":
        return cls(BrainConfig.load(path))

    def _history(self, conversation_id: str) -> list[dict[str, str]]:
        with self._conversation_lock:
            history = list(self._conversations.get(conversation_id, []))
        message_limit = max(2, self.config.max_history_messages)
        message_limit -= message_limit % 2
        history = history[-message_limit:]
        selected: list[dict[str, str]] = []
        size = 0
        for index in range(len(history), 0, -2):
            pair = history[index - 2:index]
            pair_size = sum(len(message.get("content", "")) for message in pair)
            if size + pair_size > self.config.max_history_chars:
                break
            selected[0:0] = pair
            size += pair_size
        return selected

    async def stream(
        self,
        text: str,
        conversation_id: str = "default",
        *,
        project_id: str = "",
        owner_id: str = "local-user",
    ) -> AsyncIterator[Event]:
        conversation_id = conversation_id.strip()[:128] or "default"
        project_context = ""
        project_pack = None
        if project_id:
            self.feature_choices.require_enabled("intelligence.project_context")
            project_pack = self.project_intelligence.context.compile(
                project_id,
                owner_id=owner_id,
                query=text,
                max_tokens=max(128, self.config.max_context_chars // 4),
            )
            project_context = project_pack.text
        intent = ""
        answer: list[str] = []
        completed = False
        async for event in self.orchestrator.run(
            text,
            self._history(conversation_id),
            project_context,
        ):
            if project_pack is not None and event.type.value == "context.ready":
                event.data["project"] = {
                    "id": project_pack.project_id,
                    "items": len(project_pack.included_ids),
                    "estimated_tokens": project_pack.estimated_tokens,
                    "omitted_items": project_pack.omitted_items,
                }
            if event.type.value == "turn.started":
                intent = str(event.data.get("intent", ""))
            elif event.type.value == "response.delta":
                answer.append(str(event.data.get("text", "")))
            elif event.type.value == "turn.completed":
                completed = True
            yield event
        if completed and intent == "chat" and answer:
            with self._conversation_lock:
                messages = self._conversations.setdefault(conversation_id, [])
                messages.extend([
                    {"role": "user", "content": text},
                    {"role": "assistant", "content": "".join(answer)},
                ])
                keep = max(2, self.config.max_history_messages)
                keep -= keep % 2
                if len(messages) > keep:
                    del messages[:-keep]

    def reset_conversation(self, conversation_id: str = "default") -> None:
        conversation_id = conversation_id.strip()[:128] or "default"
        with self._conversation_lock:
            self._conversations.pop(conversation_id, None)

    def prepare_coding_workspace(self, session_id: str) -> PreparedWorkspace:
        session = self.coding_sessions.get(session_id)
        if session.isolation == IsolationMode.WORKTREE:
            self.feature_choices.require_enabled("coding.isolated_worktrees", workspace=session.workspace)
        return self.workspace_manager.prepare(session)

    def provider_status(self) -> dict[str, object]:
        status = self.registry.diagnostics()
        try:
            public_endpoint = OpenAICompatibleProvider(self.config.model_base_url, self.config.model_name).base_url if self.config.model_base_url else ""
        except ProviderValidationError:
            public_endpoint = ""
        status.update({
            "endpoint": public_endpoint,
            "model": self.config.model_name,
            "api_key_env": self.config.api_key_env,
            "api_key_configured": self._runtime_api_key_configured or bool(self.config.api_key),
            "credential_persisted": self._model_credential_persisted,
            "secret_storage": {
                "available": self.secret_store.available,
                "backend": self.secret_store.backend,
            },
            "validation": self.provider_validation,
        })
        return status

    async def configure_provider(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        validate: bool = True,
        *,
        persist_settings: bool = False,
        remember_key: bool = False,
    ) -> dict[str, object]:
        """Validate first, then atomically activate a provider for this process."""
        if remember_key and not persist_settings:
            raise ValueError("Remembering a key requires saved connection settings")
        if model.strip().lower().startswith("whisper"):
            raise ProviderValidationError("Whisper is a voice transcription model. Choose a chat model such as openai/gpt-oss-120b.")
        resolved_key = api_key or self._model_api_key or self.config.api_key
        normalized_url = OpenAICompatibleProvider(base_url, model).base_url
        if not resolved_key and self.speech_provider and self.speech_provider.base_url == normalized_url:
            resolved_key = self.speech_provider.api_key
        provider = OpenAICompatibleProvider(base_url, model, resolved_key)
        result: dict[str, object] = await provider.validate() if validate else {"ok": True}
        if persist_settings:
            if remember_key:
                if not self.secret_store.available:
                    raise SecretStoreError("Secure credential storage is unavailable on this system")
                self.secret_store.set("llm", provider.api_key)
                self._model_credential_persisted = True
            else:
                self.secret_store.delete("llm")
                self._model_credential_persisted = False
            self.settings.update_section(
                "llm",
                {
                    "active": True,
                    "base_url": provider.base_url,
                    "model": provider.model,
                    "credential_stored": self._model_credential_persisted,
                },
            )
        self.registry.set_primary(provider)
        self.config.model_base_url = provider.base_url
        self.config.model_name = provider.model
        self._model_api_key = provider.api_key
        self._runtime_api_key_configured = bool(provider.api_key)
        self.provider_validation = {"status": "connected", "message": "Connection validated", **result}
        return self.provider_status()

    async def validate_configured_provider(self) -> dict[str, object]:
        if not self.config.model_base_url:
            return self.provider_status()
        try:
            provider = OpenAICompatibleProvider(
                self.config.model_base_url,
                self.config.model_name,
                self._model_api_key or self.config.api_key,
            )
            result = await provider.validate()
            self.provider_validation = {"status": "connected", "message": "Connection validated", **result}
        except ProviderValidationError as exc:
            self.provider_validation = {"status": "error", "message": str(exc)}
        return self.provider_status()

    def use_demo_provider(self) -> dict[str, object]:
        self.registry.remove("openai_compatible")
        self.registry.last_error = ""
        self.config.model_base_url = ""
        self.config.model_name = "demo"
        self._runtime_api_key_configured = bool(self.config.api_key)
        saved = self.settings.section("llm")
        if saved:
            saved["active"] = False
            self.settings.update_section("llm", saved)
        self.provider_validation = {"status": "demo", "message": "Deterministic fallback is active"}
        return self.provider_status()

    def speech_status(self) -> dict[str, object]:
        endpoint = ""
        if self.speech_provider:
            endpoint = self.speech_provider.base_url
        return {
            "configured": self.speech_provider is not None,
            "provider": self.speech_provider.name if self.speech_provider else "browser",
            "endpoint": endpoint,
            "model": self.config.speech_model,
            "api_key_env": self.config.speech_api_key_env,
            "api_key_configured": self._runtime_speech_key_configured or bool(self.config.speech_api_key),
            "credential_persisted": self._speech_credential_persisted,
            "secret_storage": {
                "available": self.secret_store.available,
                "backend": self.secret_store.backend,
            },
            "validation": self.speech_validation,
        }

    async def configure_speech_provider(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        *,
        persist_settings: bool = False,
        remember_key: bool = False,
    ) -> dict[str, object]:
        if remember_key and not persist_settings:
            raise ValueError("Remembering a key requires saved connection settings")
        provider = OpenAICompatibleTranscriptionProvider(
            base_url,
            model,
            api_key or self._speech_api_key or self.config.speech_api_key,
        )
        result = await provider.validate()
        if persist_settings:
            if remember_key:
                if not self.secret_store.available:
                    raise SecretStoreError("Secure credential storage is unavailable on this system")
                self.secret_store.set("stt", provider.api_key)
                self._speech_credential_persisted = True
            else:
                self.secret_store.delete("stt")
                self._speech_credential_persisted = False
            self.settings.update_section(
                "stt",
                {
                    "active": True,
                    "base_url": provider.base_url,
                    "model": provider.model,
                    "credential_stored": self._speech_credential_persisted,
                },
            )
        self.speech_provider = provider
        self.config.speech_base_url = provider.base_url
        self.config.speech_model = provider.model
        self._speech_api_key = provider.api_key
        self._runtime_speech_key_configured = bool(provider.api_key)
        self.speech_validation = {"status": "connected", "message": "Transcription connection validated", **result}
        return self.speech_status()

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        if not self.speech_provider:
            raise ProviderValidationError("No transcription endpoint is configured. Open Setup → Voice transcription.")
        return await self.speech_provider.transcribe(audio, content_type)

    def tts_status(self) -> dict[str, object]:
        return {
            "configured": self.tts_provider is not None,
            "provider": "kokoro" if self.tts_provider else "browser_fallback",
            "endpoint": self.tts_endpoint,
            "model": self.tts_model,
            "voice": self.tts_voice,
            "open_source": True,
            "license": "Apache-2.0",
            "validation": self.tts_validation,
        }

    async def configure_tts_provider(self, base_url: str, model: str, voice: str) -> dict[str, object]:
        provider = OpenAICompatibleTTSProvider(base_url, model, voice)
        result = await provider.validate()
        self.tts_endpoint = provider.base_url
        self.tts_model = provider.model
        self.tts_voice = provider.voice
        self.settings.update_section("tts", {
            "active": True,
            "base_url": provider.base_url,
            "model": provider.model,
            "voice": provider.voice,
        })
        self.tts_provider = provider
        self.tts_validation = {"status": "connected", "message": "Local Kokoro voice connected", **result}
        return self.tts_status()

    async def synthesize(self, text: str, speed: float = 1.0) -> tuple[bytes, str]:
        if not self.tts_provider:
            raise ProviderValidationError("Local Kokoro voice is not connected")
        return await self.tts_provider.synthesize(text, speed)
