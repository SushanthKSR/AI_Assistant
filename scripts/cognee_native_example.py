#!/usr/bin/env python3
"""Build the small, native Cognee graph shown by the AI Brain demo.

This script intentionally runs in Cognee's isolated virtual environment.  It
does not read application API keys and stores its databases below the app's
data directory.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


DATASET = "laya_case_intelligence"
EXAMPLE_TEXT = (
    "The Example Attachment Bundle contains Case Alpha and Case Beta. "
    "The Laya baseline model proposes candidate links between cases. "
    "The Case-link Evidence Schema records source pages and confidence for each candidate link. "
    "A human reviewer approves uncertain links before they are merged."
)


def _configure_isolated_runtime(root: Path) -> None:
    for key in list(os.environ):
        if key.startswith(("LLM_", "EMBEDDING_", "OPENAI_", "BAML_")):
            os.environ.pop(key, None)
    for key in ("COGNEE_SKIP_PREFLIGHT", "COGNEE_SKIP_CONNECTION_TEST", "MOCK_EMBEDDING"):
        os.environ.pop(key, None)
    root.mkdir(parents=True, exist_ok=True)
    os.chdir(root)
    os.environ.update(
        {
            "DATA_ROOT_DIRECTORY": str(root / "data"),
            "SYSTEM_ROOT_DIRECTORY": str(root / "system"),
            "CACHE_ROOT_DIRECTORY": str(root / "cache" / "cognee"),
            "COGNEE_LOGS_DIR": str(root / "logs"),
            "COGNEE_REPOS_DIR": str(root / "repos"),
            "TELEMETRY_DISABLED": "1",
            "GRAPH_EXTRACTOR": "gliner_demo",
            "SUMMARY_METHOD": "from_extraction",
        }
    )


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())[:160]


def _graph_snapshot(nodes: list[Any], edges: list[Any]) -> dict[str, Any]:
    visible_nodes: list[dict[str, str]] = []
    node_ids: set[str] = set()
    for node in nodes[:40]:
        node_id, properties = str(node[0]), dict(node[1] or {})
        node_ids.add(node_id)
        label = properties.get("name") or properties.get("title") or properties.get("text")
        visible_nodes.append(
            {
                "id": node_id,
                "label": _clean(label) or _clean(properties.get("type")) or "Knowledge item",
                "type": _clean(properties.get("type")) or "Node",
            }
        )
    visible_edges: list[dict[str, str]] = []
    for edge in edges[:80]:
        source, target = str(edge[0]), str(edge[1])
        if source not in node_ids or target not in node_ids:
            continue
        relationship = edge[2] if len(edge) > 2 else "related_to"
        visible_edges.append(
            {"source": source, "target": target, "label": _clean(relationship) or "related_to"}
        )
    return {"nodes": visible_nodes, "edges": visible_edges}


async def build(root: Path, output: Path) -> dict[str, Any]:
    _configure_isolated_runtime(root)
    import cognee
    from cognee.infrastructure.databases.graph import get_graph_engine
    from cognee.tasks.graph.gliner_demo import get_gliner_demo_tasks

    # Re-running the example is deterministic and refreshes only this isolated demo graph.
    await cognee.prune.prune_data()
    await cognee.prune.prune_system(metadata=True)
    await cognee.add(EXAMPLE_TEXT, dataset_name=DATASET)
    tasks = await get_gliner_demo_tasks(
        entity_types=["case", "document", "model", "schema", "person", "decision"],
        relation_types=["contains", "proposes", "records", "approves", "requires"],
        model_name="fastino/gliner2.5-small-v1",
    )
    await cognee.run_custom_pipeline(
        tasks=tasks,
        dataset=DATASET,
        pipeline_name="cognify_pipeline",
    )
    graph = await get_graph_engine()
    nodes, edges = await graph.get_graph_data()
    html_path = root / "laya_graph.html"
    await cognee.visualize_graph(str(html_path), dataset=DATASET, full=True)
    snapshot = {
        "provider": "Cognee",
        "mode": "native",
        "status": "active",
        "version": cognee.__version__,
        "dataset": DATASET,
        "synced_at": datetime.now(UTC).isoformat(),
        "source": {
            "title": "Laya case-linking example",
            "uri": "demo://attachments/case-bundle",
            "synthetic": True,
        },
        "operation": {
            "api": "add + native graph pipeline",
            "extractor": "gliner_demo",
            "model": "fastino/gliner2.5-small-v1",
            "llm_key_used": False,
            "items_processed": 1,
        },
        "graph": _graph_snapshot(nodes, edges),
        "visualization_path": str(html_path),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    return snapshot


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    snapshot = asyncio.run(build(args.root.resolve(), args.output.resolve()))
    print(
        "AIBRAIN_RESULT="
        + json.dumps(
            {
                "status": snapshot["status"],
                "version": snapshot["version"],
                "nodes": len(snapshot["graph"]["nodes"]),
                "edges": len(snapshot["graph"]["edges"]),
            }
        )
    )


if __name__ == "__main__":
    main()
