from __future__ import annotations

import asyncio
import json
import socket
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .base import LLMProvider


class ProviderValidationError(ValueError):
    """A connection error safe to return to the local setup UI."""


class TranscriptionError(RuntimeError):
    """A transcription failure safe to return to the local UI."""


class SpeechSynthesisError(RuntimeError):
    """A speech-synthesis failure safe to return to the local UI."""


def normalize_base_url(value: str) -> str:
    """Validate an OpenAI-compatible API root without retaining URL secrets."""
    value = value.strip().rstrip("/")
    if not value:
        raise ProviderValidationError("Endpoint URL is required")
    if len(value) > 2048:
        raise ProviderValidationError("Endpoint URL is too long")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ProviderValidationError("Endpoint must be an http:// or https:// URL")
    if parsed.username or parsed.password:
        raise ProviderValidationError("Put credentials in the API key field, not the endpoint URL")
    if parsed.query or parsed.fragment:
        raise ProviderValidationError("Endpoint URL cannot contain a query string or fragment")
    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


class OpenAICompatibleProvider(LLMProvider):
    name = "openai_compatible"

    def __init__(self, base_url: str, model: str, api_key: str = "", timeout: float = 45.0):
        self.base_url = normalize_base_url(base_url)
        self.model = model.strip()
        if not self.model:
            raise ProviderValidationError("Model name is required")
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self, accept: str = "application/json") -> dict[str, str]:
        headers = {"Accept": accept, "User-Agent": "aibrain/0.2"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def _safe_error(exc: BaseException) -> ProviderValidationError:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
            if exc.code in {401, 403}:
                return ProviderValidationError(f"Authentication failed (HTTP {exc.code})")
            return ProviderValidationError(f"Endpoint returned HTTP {exc.code}")
        if isinstance(exc, (urllib.error.URLError, TimeoutError, socket.timeout)):
            reason = getattr(exc, "reason", exc)
            return ProviderValidationError(f"Could not reach endpoint: {reason}")
        if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
            return ProviderValidationError("Endpoint returned an invalid models response")
        return ProviderValidationError(f"Connection check failed: {type(exc).__name__}")

    async def validate(self) -> dict[str, Any]:
        """Check endpoint reachability/auth without sending a chat prompt."""
        def worker() -> dict[str, Any]:
            started = time.monotonic()
            req = urllib.request.Request(f"{self.base_url}/models", headers=self._headers())
            try:
                with urllib.request.urlopen(req, timeout=min(self.timeout, 15.0)) as response:
                    payload = json.loads(response.read(2_000_000).decode("utf-8"))
            except BaseException as exc:
                raise self._safe_error(exc) from None
            if not isinstance(payload, dict) or not isinstance(payload.get("data", []), list):
                raise ProviderValidationError("Endpoint returned an invalid models response")
            models = [str(item.get("id")) for item in payload.get("data", []) if isinstance(item, dict) and item.get("id")]
            return {
                "ok": True,
                "latency_ms": round((time.monotonic() - started) * 1000, 1),
                "model_available": self.model in models if models else None,
                "models_returned": len(models),
            }

        return await asyncio.to_thread(worker)

    async def stream(self, messages: list[dict[str, str]], **options: Any) -> AsyncIterator[str]:
        queue: asyncio.Queue[str | BaseException | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def worker() -> None:
            try:
                body = json.dumps({"model": self.model, "messages": messages, "stream": True, **options}).encode()
                headers = self._headers("text/event-stream")
                headers["Content-Type"] = "application/json"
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
                if isinstance(exc, urllib.error.HTTPError):
                    exc.close()
                loop.call_soon_threadsafe(queue.put_nowait, exc)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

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


class OpenAICompatibleTranscriptionProvider:
    name = "openai_compatible"

    def __init__(self, base_url: str, model: str = "whisper-1", api_key: str = "", timeout: float = 60.0):
        self.base_url = normalize_base_url(base_url)
        self.model = model.strip()
        if not self.model:
            raise ProviderValidationError("Transcription model name is required")
        self.api_key = api_key
        self.timeout = timeout

    async def validate(self) -> dict[str, Any]:
        return await OpenAICompatibleProvider(self.base_url, self.model, self.api_key, self.timeout).validate()

    async def transcribe(self, audio: bytes, content_type: str = "audio/webm") -> str:
        def worker() -> str:
            boundary = f"aibrain-{uuid.uuid4().hex}"
            extension = {"audio/wav": "wav", "audio/ogg": "ogg", "audio/mp4": "m4a"}.get(content_type.split(";", 1)[0], "webm")
            parts = [
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{self.model}\r\n".encode(),
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"voice.{extension}\"\r\nContent-Type: {content_type}\r\n\r\n".encode(),
                audio,
                f"\r\n--{boundary}--\r\n".encode(),
            ]
            headers = {
                "Accept": "application/json",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "aibrain/0.2",
            }
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            request = urllib.request.Request(f"{self.base_url}/audio/transcriptions", data=b"".join(parts), headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read(2_000_000).decode("utf-8"))
            except BaseException as exc:
                safe = OpenAICompatibleProvider._safe_error(exc)
                raise TranscriptionError(str(safe)) from None
            text = payload.get("text") if isinstance(payload, dict) else None
            if not isinstance(text, str) or not text.strip():
                raise TranscriptionError("Transcription endpoint returned no text")
            return text.strip()

        return await asyncio.to_thread(worker)


class OpenAICompatibleTTSProvider:
    """OpenAI-compatible speech synthesis, including local Kokoro servers."""

    name = "openai_compatible_tts"

    def __init__(
        self,
        base_url: str,
        model: str = "kokoro",
        voice: str = "bm_george",
        api_key: str = "",
        timeout: float = 90.0,
    ):
        self.base_url = normalize_base_url(base_url)
        self.model = model.strip()
        self.voice = voice.strip()
        if not self.model or not self.voice:
            raise ProviderValidationError("Speech model and voice are required")
        self.api_key = api_key
        self.timeout = timeout

    async def validate(self) -> dict[str, Any]:
        return await OpenAICompatibleProvider(self.base_url, self.model, self.api_key, self.timeout).validate()

    async def synthesize(self, text: str, speed: float = 1.0) -> tuple[bytes, str]:
        text = text.strip()
        if not text:
            raise SpeechSynthesisError("Speech text is required")
        if len(text) > 12_000:
            raise SpeechSynthesisError("Speech text is too long")

        def worker() -> tuple[bytes, str]:
            body = json.dumps({
                "model": self.model,
                "voice": self.voice,
                "input": text,
                "response_format": "wav",
                "speed": max(0.5, min(float(speed), 2.0)),
            }).encode()
            headers = {
                "Accept": "audio/wav,audio/*",
                "Content-Type": "application/json",
                "User-Agent": "aibrain/0.2",
            }
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            request = urllib.request.Request(f"{self.base_url}/audio/speech", data=body, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    audio = response.read(25_000_001)
                    content_type = response.headers.get_content_type()
            except BaseException as exc:
                safe = OpenAICompatibleProvider._safe_error(exc)
                raise SpeechSynthesisError(str(safe)) from None
            if not audio or len(audio) > 25_000_000:
                raise SpeechSynthesisError("Speech endpoint returned invalid audio")
            return audio, content_type if content_type.startswith("audio/") else "audio/wav"

        return await asyncio.to_thread(worker)
