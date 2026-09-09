from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .security import safe_path


@dataclass(slots=True)
class ToolResult:
    name: str
    summary: str
    content: str


class FileTools:
    SKIP = {".git", ".aibrain", "node_modules", ".venv", "dist", "build", "__pycache__"}

    def __init__(self, roots: list[Path]):
        self.roots = [r.resolve() for r in roots]

    def read(self, path: str, max_chars: int = 20_000) -> ToolResult:
        target = safe_path(path, self.roots)
        if not target.is_file():
            raise FileNotFoundError(target)
        content = target.read_text(encoding="utf-8", errors="replace")[:max_chars]
        return ToolResult("file.read", f"Read {target.name}", content)

    def search(self, needle: str, limit: int = 30) -> ToolResult:
        matches: list[str] = []
        folded = needle.casefold()
        for root in self.roots:
            for base, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d not in self.SKIP]
                for name in files:
                    path = Path(base) / name
                    try:
                        if path.stat().st_size > 1_000_000:
                            continue
                        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                            if folded in line.casefold():
                                matches.append(f"{path.relative_to(root)}:{number}: {line.strip()[:180]}")
                                if len(matches) >= limit:
                                    return ToolResult("file.search", f"Found {len(matches)} matches", "\n".join(matches))
                    except (OSError, UnicodeError):
                        continue
        return ToolResult("file.search", f"Found {len(matches)} matches", "\n".join(matches) or "No matches")

