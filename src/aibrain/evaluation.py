from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from time import time


class EvaluationStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("""CREATE TABLE IF NOT EXISTS turns (
            id INTEGER PRIMARY KEY, created_at REAL, duration_ms REAL, provider TEXT,
            intent TEXT, context_count INTEGER, success INTEGER, error TEXT, metadata TEXT
        )""")
        self.db.commit()

    def record(self, started: float, provider: str, intent: str, context_count: int, success: bool, error: str = "", **metadata: object) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO turns(created_at,duration_ms,provider,intent,context_count,success,error,metadata) VALUES(?,?,?,?,?,?,?,?)",
                (time(), (time() - started) * 1000, provider, intent, context_count, int(success), error, json.dumps(metadata)),
            )

    def summary(self) -> dict[str, object]:
        row = self.db.execute("SELECT COUNT(*) turns, COALESCE(AVG(duration_ms),0) latency, COALESCE(SUM(success),0) successes FROM turns").fetchone()
        return {"turns": row[0], "average_latency_ms": round(row[1], 1), "success_rate": round(row[2] / row[0], 3) if row[0] else 0}

    def recent(self, limit: int = 12) -> list[dict[str, object]]:
        rows = self.db.execute(
            "SELECT created_at,duration_ms,provider,intent,context_count,success,error FROM turns ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {"created_at": r[0], "duration_ms": round(r[1], 1), "provider": r[2], "intent": r[3],
             "context_count": r[4], "success": bool(r[5]), "error": r[6]}
            for r in rows
        ]
