from __future__ import annotations

import asyncio
import json
import urllib.request
from collections.abc import AsyncIterator
from typing import Any

from .base import LLMProvider


class OpenAICompatibleProvider(LLMProvider):
    name = "openai_compatible"

    def __init__(self, base_url: str, model: str, api_key: str = "", timeout: float = 45.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout

    async def stream(self, messages: list[dict[str, str]], **options: Any) -> AsyncIterator[str]:
        queue: asyncio.Queue[str | BaseException | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def worker() -> None:
            try:
                body = json.dumps({"model": self.model, "messages": messages, "stream": True, **options}).encode()
                headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
                if self.api_key:
                    headers["Authorization"] = f"Bearer {self.api_key}"
                req = urllib.request.Request(f"{self.base_url}/chat/completions", data=body, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as response:
                    for raw in response:
                        line = raw.decode("utf-8", "replace").strip()
                        if not line.startswith("data:") or line == "data: [DONE]":
                            continue
                        event = json.loads(line[5:].strip())
                        text = event.get("choices", [{}])[0].get("delta", {}).get("content")
                        if text:
                            loop.call_soon_threadsafe(queue.put_nowait, text)
            except BaseException as exc:
                loop.call_soon_threadsafe(queue.put_nowait, exc)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        await asyncio.to_thread(lambda: None)
        loop.run_in_executor(None, worker)
        while True:
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, BaseException):
                raise item
            yield item

    def capabilities(self) -> set[str]:
        return {"fast_chat", "deep_reasoning"}

