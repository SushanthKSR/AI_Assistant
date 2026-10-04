from __future__ import annotations

from collections.abc import AsyncIterator

from .providers import LLMProvider


class ProviderRegistry:
    def __init__(self) -> None:
        self._llms: list[LLMProvider] = []
        self.active_name = "none"
        self.last_error = ""

    def register_llm(self, provider: LLMProvider, primary: bool = False) -> None:
        if primary:
            self._llms.insert(0, provider)
        else:
            self._llms.append(provider)
        if self.active_name == "none":
            self.active_name = provider.name

    def set_primary(self, provider: LLMProvider) -> None:
        self._llms = [item for item in self._llms if item.name != provider.name]
        self._llms.insert(0, provider)
        self.active_name = provider.name
        self.last_error = ""

    def remove(self, name: str) -> None:
        self._llms = [provider for provider in self._llms if provider.name != name]
        if self.active_name == name:
            self.active_name = self._llms[0].name if self._llms else "none"

    @property
    def names(self) -> list[str]:
        return [p.name for p in self._llms]

    @property
    def preferred_name(self) -> str:
        return self._llms[0].name if self._llms else "none"

    def diagnostics(self) -> dict[str, object]:
        return {
            "active": self.active_name,
            "preferred": self.preferred_name,
            "chain": self.names,
            "fallback_enabled": len(self._llms) > 1,
            "last_error": self.last_error,
        }

    async def stream(self, messages: list[dict[str, str]], capability: str = "fast_chat") -> AsyncIterator[tuple[str, str]]:
        failures: list[str] = []
        for provider in self._llms:
            if capability not in provider.capabilities() or not await provider.healthy():
                continue
            emitted = False
            try:
                async for token in provider.stream(messages):
                    emitted = True
                    self.active_name = provider.name
                    self.last_error = "; ".join(failures)
                    yield provider.name, token
                self.active_name = provider.name
                self.last_error = "; ".join(failures)
                return
            except Exception as exc:
                failures.append(f"{provider.name}: {type(exc).__name__}")
                self.last_error = failures[-1]
                if emitted:
                    raise RuntimeError("Provider failed after streaming began") from exc
        raise RuntimeError("No provider completed the request (" + ", ".join(failures) + ")")
