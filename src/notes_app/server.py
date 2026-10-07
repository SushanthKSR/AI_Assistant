from __future__ import annotations

import argparse
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .storage import NotesStore


def make_handler(store: NotesStore):
    web_root = Path(__file__).with_name("web")

    class Handler(BaseHTTPRequestHandler):
        server_version = "AIBrainNotes/0.1"

        def log_message(self, fmt: str, *args: object) -> None:
            print(f"[notes] {self.address_string()} {fmt % args}")

        def respond(self, value: object, status: int = 200) -> None:
            payload = json.dumps(value).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def read_json(self) -> dict[str, object]:
            length = int(self.headers.get("Content-Length", "0"))
            value = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(value, dict):
                raise ValueError("JSON body must be an object")
            return value

        @staticmethod
        def note_id(path: str) -> str:
            return path.removeprefix("/api/notes/").strip()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/notes":
                query = parse_qs(parsed.query)
                try:
                    notes = store.list(
                        user_id=query.get("user_id", ["local-user"])[0],
                        query=query.get("q", [""])[0],
                        archived=query.get("archived", ["false"])[0].lower() == "true",
                        tag=query.get("tag", [""])[0],
                    )
                    self.respond({"notes": [note.as_dict() for note in notes]})
                except ValueError as exc:
                    self.respond({"error": str(exc)}, 400)
                return
            target = web_root / ("index.html" if parsed.path == "/" else parsed.path.lstrip("/"))
            try:
                target = target.resolve()
                target.relative_to(web_root.resolve())
                payload = target.read_bytes()
            except (OSError, ValueError):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self) -> None:
            if urlparse(self.path).path != "/api/notes":
                self.send_error(404)
                return
            try:
                body = self.read_json()
                note = store.create(
                    user_id=str(body.get("user_id", "local-user")),
                    title=str(body.get("title", "Untitled")),
                    body=str(body.get("body", "")),
                    tags=[str(tag) for tag in body.get("tags", [])],
                )
                self.respond(note.as_dict(), 201)
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                self.respond({"error": str(exc)}, 400)

        def do_PATCH(self) -> None:
            path = urlparse(self.path).path
            if not path.startswith("/api/notes/"):
                self.send_error(404)
                return
            try:
                body = self.read_json()
                fields = {
                    key: body[key]
                    for key in ("title", "body", "tags", "pinned", "archived")
                    if key in body
                }
                if "tags" in fields:
                    fields["tags"] = [str(tag) for tag in fields["tags"]]
                note = store.update(
                    self.note_id(path),
                    user_id=str(body.get("user_id", "local-user")),
                    **fields,
                )
                self.respond(note.as_dict())
            except KeyError as exc:
                self.respond({"error": str(exc)}, 404)
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                self.respond({"error": str(exc)}, 400)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            if not parsed.path.startswith("/api/notes/"):
                self.send_error(404)
                return
            try:
                user_id = parse_qs(parsed.query).get("user_id", ["local-user"])[0]
                store.delete(self.note_id(parsed.path), user_id=user_id)
                self.respond({"ok": True})
            except KeyError as exc:
                self.respond({"error": str(exc)}, 404)
            except ValueError as exc:
                self.respond({"error": str(exc)}, 400)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local AI Brain notes app")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--data", type=Path, default=Path(".notes/notes.db"))
    args = parser.parse_args()
    store = NotesStore(args.data.resolve())
    server = ThreadingHTTPServer((args.host, args.port), make_handler(store))
    print(f"Notes is ready at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Notes")
    finally:
        server.server_close()
        store.close()
