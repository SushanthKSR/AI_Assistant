from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from time import time
from typing import Any


class EventType(StrEnum):
    TURN_STARTED = "turn.started"
    CONTEXT = "context.ready"
    ROUTE = "route.selected"
    TOOL = "tool.result"
    TOKEN = "response.delta"
    MEMORY = "memory.saved"
    DONE = "turn.completed"
    ERROR = "turn.error"


@dataclass(slots=True)
class Event:
    type: EventType
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["type"] = self.type.value
        return payload

