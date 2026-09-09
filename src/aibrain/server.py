from __future__ import annotations

import asyncio
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .runtime import Brain


def make_handler(brain: Brain):
    web_root = Path(__file__).with_name("web")

    class Handler(BaseHTTPRequestHandler):
        server_version = "AIBrain/0.1"

        def log_message(self, fmt: str, *args: object) -> None:
            print(f"[aibrain] {self.address_string()} {fmt % args}")

        def json_response(self, data: object, status: int = 200) -> None:
            payload = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def read_json(self) -> dict[str, object]:
            length = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/health":
                self.json_response({"status": "ok", "providers": brain.registry.names})
                return
            if path == "/api/state":
                self.json_response({
                    "providers": brain.registry.names,
                    "metrics": brain.evaluation.summary(),
                    "activity": brain.evaluation.recent(),
                    "memories": [{"id": m.id, "title": m.title, "content": m.content, "note_path": m.note_path} for m in brain.memory.recent()],
                    "system": {"mode": "local_control_plane", "vault": str(brain.config.vault_path),
                               "allowed_roots": [str(root) for root in brain.config.allowed_roots],
                               "model": brain.config.model_name, "version": "0.1.0"},
                })
                return
            target = web_root / ("index.html" if path == "/" else path.lstrip("/"))
            try:
                target = target.resolve()
                target.relative_to(web_root.resolve())
                data = target.read_bytes()
            except (OSError, ValueError):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/utility":
                try:
                    body = self.read_json()
                    action = str(body.get("action", ""))
                    value = str(body.get("value", "")).strip()
                    if not value:
                        raise ValueError("A value is required")
                    if action == "memory.save":
                        item = brain.memory.save(value, source="utility_panel")
                        result = {"saved": bool(item), "item": {"id": item.id, "title": item.title, "content": item.content} if item else None}
                    elif action == "memory.search":
                        result = {"items": [{"id": m.id, "title": m.title, "content": m.content, "score": m.score} for m in brain.memory.search(value)]}
                    elif action == "file.search":
                        item = brain.tools.search(value)
                        result = {"name": item.name, "summary": item.summary, "content": item.content}
                    elif action == "file.read":
                        item = brain.tools.read(value)
                        result = {"name": item.name, "summary": item.summary, "content": item.content}
                    else:
                        raise ValueError("Unknown utility action")
                    self.json_response(result)
                except (ValueError, json.JSONDecodeError, OSError, PermissionError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path != "/api/stream":
                self.send_error(404)
                return
            try:
                body = self.read_json()
                text = str(body.get("text", "")).strip()
                if not text:
                    raise ValueError("Message is required")
            except (ValueError, json.JSONDecodeError) as exc:
                self.json_response({"error": str(exc)}, 400)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()

            async def send() -> None:
                async for event in brain.stream(text):
                    self.wfile.write((json.dumps(event.as_dict()) + "\n").encode())
                    self.wfile.flush()

            try:
                asyncio.run(send())
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def serve(brain: Brain) -> None:
    server = ThreadingHTTPServer((brain.config.host, brain.config.port), make_handler(brain))
    print(f"AI Brain is ready at http://{brain.config.host}:{brain.config.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping AI Brain")
    finally:
        server.server_close()
