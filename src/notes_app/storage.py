from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class Note:
    id: str
    user_id: str
    title: str
    body: str
    tags: tuple[str, ...]
    pinned: bool
    archived: bool
    created_at: str
    updated_at: str

    def as_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["tags"] = list(self.tags)
        return result


class NotesStore:
    """Thread-safe SQLite note storage with strict per-user operations."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute(
                """CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    tags TEXT NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS notes_user_updated ON notes(user_id, archived, pinned, updated_at)"
            )

    @staticmethod
    def _required(value: str, label: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{label} is required")
        return normalized

    @staticmethod
    def _tags(tags: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
        normalized = {tag.strip().casefold() for tag in (tags or []) if tag.strip()}
        return tuple(sorted(normalized))

    @staticmethod
    def _note(row: sqlite3.Row) -> Note:
        return Note(
            id=row["id"],
            user_id=row["user_id"],
            title=row["title"],
            body=row["body"],
            tags=tuple(json.loads(row["tags"])),
            pinned=bool(row["pinned"]),
            archived=bool(row["archived"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def create(
        self,
        *,
        user_id: str,
        title: str = "Untitled",
        body: str = "",
        tags: list[str] | tuple[str, ...] | None = None,
    ) -> Note:
        user_id = self._required(user_id, "User id")
        title = title.strip() or "Untitled"
        timestamp = _now()
        note_id = f"note-{uuid4().hex}"
        normalized_tags = self._tags(tags)
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO notes
                   (id,user_id,title,body,tags,pinned,archived,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    note_id,
                    user_id,
                    title,
                    body,
                    json.dumps(normalized_tags),
                    0,
                    0,
                    timestamp,
                    timestamp,
                ),
            )
        return self.get(note_id, user_id=user_id)

    def get(self, note_id: str, *, user_id: str) -> Note:
        user_id = self._required(user_id, "User id")
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM notes WHERE id=? AND user_id=?",
                (note_id, user_id),
            ).fetchone()
        if row is None:
            raise KeyError("Note was not found in this user scope")
        return self._note(row)

    def list(
        self,
        *,
        user_id: str,
        query: str = "",
        archived: bool = False,
        tag: str = "",
    ) -> list[Note]:
        user_id = self._required(user_id, "User id")
        with self._lock:
            rows = self._db.execute(
                """SELECT * FROM notes
                   WHERE user_id=? AND archived=?
                   ORDER BY pinned DESC, updated_at DESC""",
                (user_id, int(archived)),
            ).fetchall()
        notes = [self._note(row) for row in rows]
        terms = [term.casefold() for term in query.split() if term.strip()]
        if terms:
            notes = [
                note
                for note in notes
                if all(
                    term in f"{note.title} {note.body} {' '.join(note.tags)}".casefold()
                    for term in terms
                )
            ]
        if tag.strip():
            selected = tag.strip().casefold()
            notes = [note for note in notes if selected in note.tags]
        return notes

    def update(
        self,
        note_id: str,
        *,
        user_id: str,
        title: str | None = None,
        body: str | None = None,
        tags: list[str] | tuple[str, ...] | None = None,
        pinned: bool | None = None,
        archived: bool | None = None,
    ) -> Note:
        current = self.get(note_id, user_id=user_id)
        values = {
            "title": (title.strip() or "Untitled") if title is not None else current.title,
            "body": body if body is not None else current.body,
            "tags": self._tags(tags) if tags is not None else current.tags,
            "pinned": pinned if pinned is not None else current.pinned,
            "archived": archived if archived is not None else current.archived,
        }
        with self._lock, self._db:
            self._db.execute(
                """UPDATE notes SET title=?,body=?,tags=?,pinned=?,archived=?,updated_at=?
                   WHERE id=? AND user_id=?""",
                (
                    values["title"],
                    values["body"],
                    json.dumps(values["tags"]),
                    int(values["pinned"]),
                    int(values["archived"]),
                    _now(),
                    note_id,
                    user_id,
                ),
            )
        return self.get(note_id, user_id=user_id)

    def delete(self, note_id: str, *, user_id: str) -> None:
        self.get(note_id, user_id=user_id)
        with self._lock, self._db:
            self._db.execute(
                "DELETE FROM notes WHERE id=? AND user_id=?",
                (note_id, user_id),
            )

    def close(self) -> None:
        with self._lock:
            self._db.close()
