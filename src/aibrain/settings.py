from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from threading import RLock
from typing import Any


class SettingsStore:
    """Small atomic JSON store for non-secret application settings."""

    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()

    def read(self) -> dict[str, Any]:
        with self._lock:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {}
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"Could not read application settings: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("Application settings must contain a JSON object")
        return data

    def section(self, name: str) -> dict[str, Any]:
        value = self.read().get(name, {})
        return dict(value) if isinstance(value, dict) else {}

    def update_section(self, name: str, values: dict[str, Any]) -> None:
        with self._lock:
            data = self.read()
            data[name] = values
            descriptor, temporary_name = tempfile.mkstemp(
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
            )
            temporary = Path(temporary_name)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, indent=2, sort_keys=True)
                    handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(temporary, 0o600)
                os.replace(temporary, self.path)
            finally:
                temporary.unlink(missing_ok=True)
