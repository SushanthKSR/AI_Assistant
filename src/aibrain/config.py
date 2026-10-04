from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _yaml_scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return {}
    if value[0:1] in {'"', "'"} and value[-1:] == value[0]:
        return value[1:-1]
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value.lower() in {"null", "none", "~"}:
        return None
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return value


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """Parse the small config subset used by AI Brain without a dependency."""
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        stripped = raw.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        content = stripped.split(" #", 1)[0].rstrip()
        lines.append((len(raw) - len(stripped), content))

    def block(index: int, indent: int) -> tuple[Any, int]:
        is_list = lines[index][1].startswith("- ")
        result: Any = [] if is_list else {}
        while index < len(lines):
            current_indent, content = lines[index]
            if current_indent < indent:
                break
            if current_indent > indent:
                raise ValueError(f"Invalid YAML indentation near: {content}")
            if is_list:
                if not content.startswith("- "):
                    break
                result.append(_yaml_scalar(content[2:].strip()))
                index += 1
                continue
            if ":" not in content:
                raise ValueError(f"Expected key: value near: {content}")
            key, value = content.split(":", 1)
            index += 1
            if value.strip():
                result[key.strip()] = _yaml_scalar(value)
            elif index < len(lines) and lines[index][0] > indent:
                result[key.strip()], index = block(index, lines[index][0])
            else:
                result[key.strip()] = {}
        return result, index

    return block(0, lines[0][0])[0] if lines else {}


@dataclass(slots=True)
class BrainConfig:
    data_dir: Path = Path(".aibrain")
    vault_path: Path = Path("vault")
    allowed_roots: list[Path] = field(default_factory=lambda: [Path.cwd()])
    model_base_url: str = ""
    model_name: str = "demo"
    api_key_env: str = "AIBRAIN_API_KEY"
    speech_base_url: str = ""
    speech_model: str = "whisper-1"
    speech_api_key_env: str = "AIBRAIN_STT_API_KEY"
    max_context_chars: int = 6000
    max_history_chars: int = 12000
    max_history_messages: int = 12
    memory_write_threshold: float = 0.82
    host: str = "127.0.0.1"
    port: int = 8765

    @classmethod
    def load(cls, path: str | Path | None = None) -> "BrainConfig":
        if path is None:
            return cls()
        source = Path(path)
        raw: dict[str, Any]
        if source.suffix.lower() == ".json":
            raw = json.loads(source.read_text(encoding="utf-8"))
        else:
            try:
                import yaml  # type: ignore
            except ImportError:
                raw = _parse_simple_yaml(source.read_text(encoding="utf-8"))
            else:
                raw = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
        runtime = raw.get("runtime", {})
        memory = raw.get("memory", {})
        repo = raw.get("repo", {})
        model = raw.get("providers", {}).get("llm", {})
        speech = raw.get("providers", {}).get("stt", {})
        base = source.parent
        resolve = lambda value: (base / os.path.expanduser(value)).resolve() if not Path(os.path.expanduser(value)).is_absolute() else Path(os.path.expanduser(value)).resolve()
        return cls(
            data_dir=resolve(runtime.get("data_dir", ".aibrain")),
            vault_path=resolve(memory.get("vault_path", "vault")),
            allowed_roots=[resolve(p) for p in repo.get("allowed_roots", ["."])],
            model_base_url=model.get("base_url", ""),
            model_name=model.get("model", "demo"),
            api_key_env=model.get("api_key_env", "AIBRAIN_API_KEY"),
            speech_base_url=speech.get("base_url", ""),
            speech_model=speech.get("model", "whisper-1"),
            speech_api_key_env=speech.get("api_key_env", "AIBRAIN_STT_API_KEY"),
            max_context_chars=int(memory.get("max_context_chars", 6000)),
            max_history_chars=int(runtime.get("max_history_chars", 12000)),
            max_history_messages=int(runtime.get("max_history_messages", 12)),
            memory_write_threshold=float(memory.get("write_threshold", 0.82)),
            host=runtime.get("host", "127.0.0.1"),
            port=int(runtime.get("port", 8765)),
        )

    @property
    def api_key(self) -> str:
        return os.getenv(self.api_key_env, "")

    @property
    def speech_api_key(self) -> str:
        return os.getenv(self.speech_api_key_env, "")

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.vault_path.mkdir(parents=True, exist_ok=True)
