from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .security import redact_secrets


@dataclass(slots=True)
class Memory:
    id: str
    title: str
    content: str
    note_path: str
    score: float = 0.0


class MemoryStore:
    def __init__(self, db_path: Path, vault_path: Path):
        self.db_path = db_path
        self.vault_path = vault_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        vault_path.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS memories (
              id TEXT PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL,
              content_hash TEXT UNIQUE NOT NULL, note_path TEXT NOT NULL,
              created_at TEXT NOT NULL, source TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(id UNINDEXED, title, content);
        """)

    def save(self, content: str, *, title: str | None = None, source: str = "conversation") -> Memory | None:
        content = redact_secrets(content.strip())
        if not content or content == "[REDACTED]":
            return None
        digest = hashlib.sha256(content.casefold().encode()).hexdigest()
        old = self.db.execute("SELECT * FROM memories WHERE content_hash=?", (digest,)).fetchone()
        if old:
            return Memory(old["id"], old["title"], old["content"], old["note_path"])
        mid = f"memory-{datetime.now().strftime('%Y%m%d')}-{uuid4().hex[:8]}"
        title = (title or content[:72]).strip(" .") or "Untitled memory"
        created = datetime.now(timezone.utc).isoformat()
        note = self.vault_path / f"{mid}.md"
        note.write_text(
            f"---\nid: {mid}\ntype: memory\ncreated_at: {created}\nsource: {source}\ntags: [aibrain]\n---\n\n# {title}\n\n{content}\n",
            encoding="utf-8",
        )
        with self.db:
            self.db.execute("INSERT INTO memories VALUES (?, ?, ?, ?, ?, ?, ?)", (mid, title, content, digest, str(note), created, source))
            self.db.execute("INSERT INTO memory_fts(id,title,content) VALUES (?, ?, ?)", (mid, title, content))
        return Memory(mid, title, content, str(note))

    def search(self, query: str, limit: int = 5) -> list[Memory]:
        terms = re.findall(r"[\w-]+", query.lower())
        if not terms:
            return []
        fts_query = " OR ".join(f'"{term}"' for term in terms[:12])
        rows = self.db.execute(
            "SELECT m.*, bm25(memory_fts) AS rank FROM memory_fts JOIN memories m ON m.id=memory_fts.id WHERE memory_fts MATCH ? ORDER BY rank LIMIT ?",
            (fts_query, limit),
        ).fetchall()
        return [Memory(r["id"], r["title"], r["content"], r["note_path"], -float(r["rank"])) for r in rows]

    def recent(self, limit: int = 10) -> list[Memory]:
        rows = self.db.execute("SELECT * FROM memories ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [Memory(r["id"], r["title"], r["content"], r["note_path"]) for r in rows]

