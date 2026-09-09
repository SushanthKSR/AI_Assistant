from __future__ import annotations

from collections.abc import AsyncIterator

from .config import BrainConfig
from .evaluation import EvaluationStore
from .events import Event
from .memory import MemoryStore
from .orchestrator import Orchestrator
from .providers import DemoLLMProvider, OpenAICompatibleProvider
from .registry import ProviderRegistry
from .tools import FileTools


class Brain:
    def __init__(self, config: BrainConfig):
        self.config = config
        config.ensure_dirs()
        self.memory = MemoryStore(config.data_dir / "brain.db", config.vault_path)
        self.evaluation = EvaluationStore(config.data_dir / "evaluation.db")
        self.registry = ProviderRegistry()
        if config.model_base_url:
            self.registry.register_llm(OpenAICompatibleProvider(config.model_base_url, config.model_name, config.api_key), primary=True)
        self.registry.register_llm(DemoLLMProvider())
        self.tools = FileTools(config.allowed_roots)
        self.orchestrator = Orchestrator(config, self.registry, self.memory, self.tools, self.evaluation)

    @classmethod
    def from_config(cls, path: str | None = None) -> "Brain":
        return cls(BrainConfig.load(path))

    async def stream(self, text: str) -> AsyncIterator[Event]:
        async for event in self.orchestrator.run(text):
            yield event

