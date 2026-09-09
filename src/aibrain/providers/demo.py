from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from typing import Any

from .base import LLMProvider


class DemoLLMProvider(LLMProvider):
    """A keyless provider that makes the full runtime immediately testable."""

    name = "demo"

    async def stream(self, messages: list[dict[str, str]], **options: Any) -> AsyncIterator[str]:
        user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        context = next((m["content"] for m in messages if m["role"] == "system" and "MEMORY CONTEXT" in m["content"]), "")
        if context and "No relevant memory" not in context:
            answer = f"I found relevant context in your brain. Based on it, here is my take on ‘{user}’: the saved notes point to the decisions shown in the context panel. Connect a real OpenAI-compatible endpoint in brain.yaml for model-generated reasoning."
        else:
            answer = f"I heard: “{user}”. The voice, memory, tool-policy, routing, and telemetry path is working end to end. Connect an OpenAI-compatible model in brain.yaml for full reasoning. You can also say “remember that …”, “search files for …”, or “what do you remember about …”."
        for chunk in re.findall(r"\S+\s*", answer):
            await asyncio.sleep(0.012)
            yield chunk

