from __future__ import annotations

from collections.abc import AsyncIterator

from .providers import LLMProvider


class ProviderRegistry:
    def __init__(self) -> None:
        self._llms: list[LLMProvider] = []

    def register_llm(self, provider: LLMProvider, primary: bool = False) -> None:
        if primary:
            self._llms.insert(0, provider)
        else:
            self._llms.append(provider)

    @property
    def names(self) -> list[str]:
        return [p.name for p in self._llms]

    async def stream(self, messages: list[dict[str, str]], capability: str = "fast_chat") -> AsyncIterator[tuple[str, str]]:
        failures: list[str] = []
        for provider in self._llms:
            if capability not in provider.capabilities() or not await provider.healthy():
                continue
            emitted = False
            try:
                async for token in provider.stream(messages):
                    emitted = True
                    yield provider.name, token
                return
            except Exception as exc:
                failures.append(f"{provider.name}: {type(exc).__name__}")
                if emitted:
                    raise RuntimeError("Provider failed after streaming began") from exc
        raise RuntimeError("No provider completed the request (" + ", ".join(failures) + ")")

