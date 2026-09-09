from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


class LLMProvider(ABC):
    name = "base"

    @abstractmethod
    async def stream(self, messages: list[dict[str, str]], **options: Any) -> AsyncIterator[str]:
        raise NotImplementedError

    def capabilities(self) -> set[str]:
        return {"fast_chat"}

    async def healthy(self) -> bool:
        return True

