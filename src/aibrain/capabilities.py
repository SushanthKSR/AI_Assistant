from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class DomainId(StrEnum):
    """Stable identifiers for the assistant's top-level product domains."""

    DAILY = "day_to_day"
    CODING = "coding"
    REASONING = "reasoning"
    SUBJECTS = "subjects"


class Availability(StrEnum):
    AVAILABLE = "available"
    IN_DEVELOPMENT = "in_development"


@dataclass(frozen=True, slots=True)
class Capability:
    id: str
    name: str
    availability: Availability

    def as_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "name": self.name,
            "availability": self.availability.value,
        }


@dataclass(frozen=True, slots=True)
class Domain:
    id: DomainId
    name: str
    availability: Availability
    capabilities: tuple[Capability, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "id": self.id.value,
            "name": self.name,
            "availability": self.availability.value,
            "capabilities": [capability.as_dict() for capability in self.capabilities],
        }


class CapabilityCatalog:
    """Read-only product capability catalog shared by every presentation layer."""

    def __init__(self, domains: tuple[Domain, ...]):
        if not domains:
            raise ValueError("At least one product domain is required")
        if len({domain.id for domain in domains}) != len(domains):
            raise ValueError("Product domain identifiers must be unique")
        self._domains = domains
        self._by_id = {domain.id: domain for domain in domains}

    @classmethod
    def default(cls) -> CapabilityCatalog:
        available = Availability.AVAILABLE
        planned = Availability.IN_DEVELOPMENT
        return cls(
            (
                Domain(DomainId.DAILY, "Day-to-day", planned),
                Domain(
                    DomainId.CODING,
                    "Coding",
                    available,
                    (
                        Capability("assistant.chat", "Coding conversation", available),
                        Capability("repository.search", "Repository search", available),
                        Capability("repository.read", "Repository file reading", available),
                        Capability("memory.explicit", "Explicit durable memory", available),
                        Capability("agent.execute", "Autonomous coding sessions", planned),
                        Capability("reverse_engineering", "Reverse engineering", planned),
                        Capability("memory.continuity", "Cross-session continuity", planned),
                    ),
                ),
                Domain(DomainId.REASONING, "Reasoning", planned),
                Domain(DomainId.SUBJECTS, "Subjects", planned),
            )
        )

    @property
    def domains(self) -> tuple[Domain, ...]:
        return self._domains

    def get(self, domain_id: DomainId | str) -> Domain:
        try:
            resolved = DomainId(domain_id)
            return self._by_id[resolved]
        except (KeyError, ValueError) as exc:
            raise KeyError(f"Unknown product domain: {domain_id}") from exc

    def snapshot(self) -> list[dict[str, object]]:
        return [domain.as_dict() for domain in self._domains]
