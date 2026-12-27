from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .feature_choices import FeatureChoice, FeatureChoiceStore


class MemoryProviderId(StrEnum):
    BUILTIN = "builtin"
    MEMO = "memo"
    MEM0 = "mem0"
    COGNEE = "cognee"
    GRAPHITI = "graphiti"
    LETTA = "letta"
    HINDSIGHT = "hindsight"
    OPENMEMORY = "openmemory"


class MemoryRole(StrEnum):
    DURABLE_FACTS = "durable_facts"
    SESSION_CONTINUITY = "session_continuity"
    USER_MEMORY = "user_memory"
    KNOWLEDGE_DISTILLATION = "knowledge_distillation"
    TEMPORAL_RELATIONSHIPS = "temporal_relationships"
    AGENT_STATE = "agent_state"
    REFLECTION = "reflection"
    SESSION_PORTABILITY = "session_portability"


class PipelinePreset(StrEnum):
    CODING_CORE = "coding_core"
    CODING_WITH_LEARNING = "coding_with_learning"
    PERSONAL_AGENT = "personal_agent"


class IntegrationMaturity(StrEnum):
    BUILT_IN = "built_in"
    SUPPORTED_ADAPTER = "supported_adapter"
    OPTIONAL_COMPLEX = "optional_complex"
    ARCHIVED_UPSTREAM = "archived_upstream"


@dataclass(frozen=True, slots=True)
class MemoryProviderSpec:
    id: MemoryProviderId
    name: str
    role: MemoryRole
    feature_id: str | None
    maturity: IntegrationMaturity
    local_capable: bool
    description: str

    def as_dict(self, choice: FeatureChoice) -> dict[str, object]:
        return {
            "id": self.id.value,
            "name": self.name,
            "role": self.role.value,
            "feature_id": self.feature_id,
            "choice": choice.value,
            "maturity": self.maturity.value,
            "local_capable": self.local_capable,
            "description": self.description,
        }


PROVIDERS: tuple[MemoryProviderSpec, ...] = (
    MemoryProviderSpec(
        MemoryProviderId.BUILTIN,
        "Built-in vault",
        MemoryRole.DURABLE_FACTS,
        None,
        IntegrationMaturity.BUILT_IN,
        True,
        "Human-readable Markdown with a local SQLite search index.",
    ),
    MemoryProviderSpec(
        MemoryProviderId.MEMO,
        "Memo",
        MemoryRole.SESSION_CONTINUITY,
        "memory.provider.memo",
        IntegrationMaturity.SUPPORTED_ADAPTER,
        True,
        "Resume coding work with compact, project-scoped context.",
    ),
    MemoryProviderSpec(
        MemoryProviderId.MEM0,
        "Mem0",
        MemoryRole.USER_MEMORY,
        "memory.provider.mem0",
        IntegrationMaturity.SUPPORTED_ADAPTER,
        True,
        "Store, find, update, and forget memories within explicit user and agent scopes.",
    ),
    MemoryProviderSpec(
        MemoryProviderId.COGNEE,
        "Cognee",
        MemoryRole.KNOWLEDGE_DISTILLATION,
        "memory.provider.cognee",
        IntegrationMaturity.SUPPORTED_ADAPTER,
        True,
        "Turn accepted project information into reusable connected knowledge.",
    ),
    MemoryProviderSpec(
        MemoryProviderId.GRAPHITI,
        "Graphiti",
        MemoryRole.TEMPORAL_RELATIONSHIPS,
        "memory.provider.graphiti",
        IntegrationMaturity.OPTIONAL_COMPLEX,
        True,
        "Track entities and facts over time with provenance and validity windows.",
    ),
    MemoryProviderSpec(
        MemoryProviderId.LETTA,
        "Letta",
        MemoryRole.AGENT_STATE,
        "memory.provider.letta",
        IntegrationMaturity.SUPPORTED_ADAPTER,
        True,
        "Provide state, identity, and long-running agent behavior.",
    ),
    MemoryProviderSpec(
        MemoryProviderId.HINDSIGHT,
        "Hindsight",
        MemoryRole.REFLECTION,
        "memory.provider.hindsight",
        IntegrationMaturity.OPTIONAL_COMPLEX,
        True,
        "Retain, recall, and reflect on experience for optional continual learning.",
    ),
    MemoryProviderSpec(
        MemoryProviderId.OPENMEMORY,
        "OpenMemory",
        MemoryRole.SESSION_PORTABILITY,
        "memory.provider.openmemory",
        IntegrationMaturity.ARCHIVED_UPSTREAM,
        True,
        "Import or export coding sessions between supported agent harnesses.",
    ),
)


PRESETS: dict[PipelinePreset, tuple[MemoryProviderId, ...]] = {
    PipelinePreset.CODING_CORE: (
        MemoryProviderId.BUILTIN,
        MemoryProviderId.MEMO,
        MemoryProviderId.MEM0,
        MemoryProviderId.COGNEE,
        MemoryProviderId.LETTA,
    ),
    PipelinePreset.CODING_WITH_LEARNING: (
        MemoryProviderId.BUILTIN,
        MemoryProviderId.MEMO,
        MemoryProviderId.MEM0,
        MemoryProviderId.COGNEE,
        MemoryProviderId.LETTA,
        MemoryProviderId.HINDSIGHT,
    ),
    PipelinePreset.PERSONAL_AGENT: (
        MemoryProviderId.BUILTIN,
        MemoryProviderId.MEMO,
        MemoryProviderId.MEM0,
        MemoryProviderId.GRAPHITI,
        MemoryProviderId.LETTA,
    ),
}


class MemoryPipelineCatalog:
    """Describe optional memory composition without activating integrations."""

    def __init__(self, choices: FeatureChoiceStore):
        self._choices = choices
        self._providers = {provider.id: provider for provider in PROVIDERS}

    def provider(self, provider_id: MemoryProviderId | str) -> MemoryProviderSpec:
        try:
            return self._providers[MemoryProviderId(provider_id)]
        except (KeyError, ValueError) as exc:
            raise KeyError(f"Unknown memory provider: {provider_id}") from exc

    def choice(self, provider: MemoryProviderSpec, workspace: str | Path | None = None) -> FeatureChoice:
        if provider.feature_id is None:
            return FeatureChoice.ENABLED
        return self._choices.choice(provider.feature_id, workspace=workspace)

    def plan(
        self,
        preset: PipelinePreset | str,
        *,
        workspace: str | Path | None = None,
    ) -> list[dict[str, object]]:
        resolved = PipelinePreset(preset)
        return [
            self._providers[provider_id].as_dict(self.choice(self._providers[provider_id], workspace))
            for provider_id in PRESETS[resolved]
        ]

    def snapshot(self, *, workspace: str | Path | None = None) -> dict[str, object]:
        return {
            "providers": [provider.as_dict(self.choice(provider, workspace)) for provider in PROVIDERS],
            "presets": {
                preset.value: [provider.value for provider in providers]
                for preset, providers in PRESETS.items()
            },
        }
