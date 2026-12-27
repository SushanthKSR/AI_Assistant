from __future__ import annotations

import json
from pathlib import Path


class NativeIntegrationCatalog:
    """Report only integration state that can be verified on disk."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.snapshot_path = self.data_dir / "integrations" / "cognee_laya.json"

    def snapshot(self) -> dict[str, object]:
        cognee = self._cognee_snapshot()
        return {
            "providers": [
                cognee,
                {
                    "name": "Graphiti",
                    "mode": "native",
                    "status": "not_configured",
                    "detail": "Needs FalkorDB or Neo4j plus a structured-output language model.",
                },
                {
                    "name": "Letta",
                    "mode": "native",
                    "status": "not_configured",
                    "detail": "Needs a Letta server and a configured model provider.",
                },
            ],
            "example": cognee if cognee.get("status") == "active" else None,
        }

    def _cognee_snapshot(self) -> dict[str, object]:
        fallback: dict[str, object] = {
            "name": "Cognee",
            "mode": "native",
            "status": "not_configured",
            "detail": "Install and sync the isolated local Cognee runtime to activate this graph.",
        }
        try:
            payload = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return fallback
        if not isinstance(payload, dict) or payload.get("provider") != "Cognee":
            return fallback
        graph = payload.get("graph")
        if payload.get("mode") != "native" or payload.get("status") != "active" or not isinstance(graph, dict):
            return fallback
        return {
            "name": "Cognee",
            "mode": "native",
            "status": "active",
            "detail": "Verified local graph extracted without an API key.",
            "version": str(payload.get("version", "unknown")),
            "synced_at": str(payload.get("synced_at", "")),
            "source": payload.get("source", {}),
            "operation": payload.get("operation", {}),
            "graph": graph,
        }
