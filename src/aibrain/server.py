from __future__ import annotations

import asyncio
import json
import mimetypes
import subprocess
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .providers import ProviderValidationError, SpeechSynthesisError, TranscriptionError
from .project_examples import ensure_laya_case_linking_project
from .runtime import Brain
from .scenario import run_complex_coding_scenario
from .secret_store import SecretStoreError
from .security import safe_path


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
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def read_json(self) -> dict[str, object]:
            length = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/api/health":
                self.json_response({"status": "ok", "provider": brain.provider_status()})
                return
            if path == "/api/state":
                self.json_response({
                    "domains": brain.capabilities.snapshot(),
                    "feature_choices": brain.feature_choices.snapshot(),
                    "coding": {
                        "sessions": [session.as_dict() for session in brain.coding_sessions.recent()],
                        "reverse_engineering": brain.reverse_engineering.status().as_dict(),
                    },
                    "providers": brain.registry.names,
                    "provider": brain.provider_status(),
                    "speech": brain.speech_status(),
                    "tts": brain.tts_status(),
                    "metrics": brain.evaluation.summary(),
                    "activity": brain.evaluation.recent(),
                    "memories": [{"id": m.id, "title": m.title, "content": m.content, "note_path": m.note_path} for m in brain.memory.recent()],
                    "memory_pipeline": brain.memory_pipeline.snapshot(),
                    "native_integrations": brain.native_integrations.snapshot(),
                    "project_intelligence": {
                        "projects": [
                            brain.project_intelligence.store.project_summary(project.id, owner_id="local-user")
                            for project in brain.project_intelligence.store.projects(owner_id="local-user")
                        ]
                    },
                    "system": {"mode": "local_control_plane", "vault": str(brain.config.vault_path),
                               "allowed_roots": [str(root) for root in brain.config.allowed_roots],
                               "model": brain.config.model_name, "version": "0.1.0"},
                })
                return
            if path == "/api/feature-choices":
                try:
                    workspace_value = parse_qs(parsed.query).get("workspace", [""])[0].strip()
                    workspace = safe_path(workspace_value, brain.config.allowed_roots) if workspace_value else None
                    if workspace is not None and not workspace.is_dir():
                        raise ValueError("Feature-choice workspace must be an existing directory")
                    self.json_response({
                        "scope": brain.feature_choices.scope_id(workspace),
                        "choices": brain.feature_choices.snapshot(workspace=workspace),
                    })
                except (ValueError, PermissionError) as exc:
                    self.json_response({"error": str(exc)}, 400)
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
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/scenario/run":
                try:
                    self.json_response(run_complex_coding_scenario())
                except (AssertionError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
                    self.json_response({"error": f"Scenario failed: {type(exc).__name__}: {exc}"}, 500)
                return
            if path == "/api/projects":
                try:
                    body = self.read_json()
                    project = brain.project_intelligence.store.create_project(
                        owner_id=str(body.get("owner_id", "local-user")),
                        name=str(body.get("name", "")),
                        objective=str(body.get("objective", "")),
                        constraints=[str(item) for item in body.get("constraints", [])],
                        metadata=dict(body.get("metadata", {})),
                    )
                    self.json_response({
                        "id": project.id,
                        "name": project.name,
                        "objective": project.objective,
                        "constraints": list(project.constraints),
                        "metadata": project.metadata,
                    }, 201)
                except (TypeError, ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/project-examples/laya":
                try:
                    self.json_response(ensure_laya_case_linking_project(brain), 201)
                except (KeyError, TypeError, ValueError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/project-context":
                try:
                    body = self.read_json()
                    brain.feature_choices.require_enabled("intelligence.project_context")
                    pack = brain.project_intelligence.context.compile(
                        str(body.get("project_id", "")),
                        owner_id=str(body.get("owner_id", "local-user")),
                        query=str(body.get("query", "")),
                        max_tokens=int(body.get("max_tokens", 1200)),
                    )
                    self.json_response(pack.as_dict())
                except (KeyError, PermissionError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path.startswith("/api/projects/"):
                try:
                    body = self.read_json()
                    parts = [part for part in path.split("/") if part]
                    if len(parts) != 4:
                        raise ValueError("Expected a project resource endpoint")
                    project_id, resource = parts[2], parts[3]
                    owner_id = str(body.get("owner_id", "local-user"))
                    store = brain.project_intelligence.store
                    if resource == "artifacts":
                        item = store.add_artifact(
                            project_id,
                            owner_id=owner_id,
                            kind=str(body.get("kind", "")),
                            title=str(body.get("title", "")),
                            summary=str(body.get("summary", "")),
                            source_uri=str(body.get("source_uri", "")),
                            content_hash=str(body.get("content_hash", "")),
                            metadata=dict(body.get("metadata", {})),
                        )
                        result = asdict(item)
                    elif resource == "decisions":
                        brain.feature_choices.require_enabled("intelligence.decision_support")
                        item = store.record_decision(
                            project_id,
                            owner_id=owner_id,
                            question=str(body.get("question", "")),
                            options=[str(value) for value in body.get("options", [])],
                            chosen_option=str(body.get("chosen_option", "")),
                            rationale=str(body.get("rationale", "")),
                            assumptions=[str(value) for value in body.get("assumptions", [])],
                            evidence_ids=[str(value) for value in body.get("evidence_ids", [])],
                            confidence=float(body.get("confidence", 0)),
                            reversibility=str(body.get("reversibility", "reversible")),
                            status=str(body.get("status", "proposed")),
                        )
                        result = asdict(item)
                    elif resource == "checkpoints":
                        brain.feature_choices.require_enabled("intelligence.automatic_checkpoints")
                        item = store.save_checkpoint(
                            project_id,
                            owner_id=owner_id,
                            session_id=str(body.get("session_id", "")),
                            summary=str(body.get("summary", "")),
                            completed=[str(value) for value in body.get("completed", [])],
                            changed=[str(value) for value in body.get("changed", [])],
                            blockers=[str(value) for value in body.get("blockers", [])],
                            next_steps=[str(value) for value in body.get("next_steps", [])],
                        )
                        result = asdict(item)
                    else:
                        raise ValueError("Unknown project resource")
                    self.json_response(result, 201)
                except (KeyError, PermissionError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/tts/configure":
                try:
                    body = self.read_json()
                    result = asyncio.run(brain.configure_tts_provider(
                        str(body.get("base_url", "")),
                        str(body.get("model", "kokoro")),
                        str(body.get("voice", "bm_george")),
                    ))
                    self.json_response(result)
                except (ProviderValidationError, ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/tts/synthesize":
                try:
                    body = self.read_json()
                    audio, content_type = asyncio.run(brain.synthesize(
                        str(body.get("text", "")),
                        float(body.get("speed", 1.0)),
                    ))
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(audio)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(audio)
                except (ProviderValidationError, SpeechSynthesisError, ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/feature-choice":
                try:
                    body = self.read_json()
                    feature_id = str(body.get("feature_id", "")).strip()
                    choice = str(body.get("choice", "")).strip()
                    workspace_value = str(body.get("workspace", "")).strip()
                    workspace = safe_path(workspace_value, brain.config.allowed_roots) if workspace_value else None
                    if workspace is not None and not workspace.is_dir():
                        raise ValueError("Feature-choice workspace must be an existing directory")
                    selected = brain.feature_choices.set_choice(feature_id, choice, workspace=workspace)
                    self.json_response({
                        "feature_id": feature_id,
                        "choice": selected.value,
                        "scope": brain.feature_choices.scope_id(workspace),
                    })
                except (KeyError, ValueError, PermissionError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/transcribe":
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0:
                        raise ValueError("Recorded audio is empty")
                    if length > 25_000_000:
                        self.json_response({"error": "Recording is too large; keep it under 25 MB"}, 413)
                        return
                    content_type = self.headers.get("Content-Type", "audio/webm").split(";", 1)[0]
                    if not (content_type.startswith("audio/") or content_type == "application/octet-stream"):
                        raise ValueError("Unsupported recording format")
                    text = asyncio.run(brain.transcribe(self.rfile.read(length), content_type))
                    self.json_response({"text": text})
                except (ProviderValidationError, TranscriptionError, ValueError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/stt/configure":
                try:
                    body = self.read_json()
                    result = asyncio.run(brain.configure_speech_provider(
                        str(body.get("base_url", "")),
                        str(body.get("model", "")),
                        str(body.get("api_key", "")),
                        persist_settings=bool(body.get("persist_settings", True)),
                        remember_key=bool(body.get("remember_key", False)),
                    ))
                    self.json_response(result)
                except (ProviderValidationError, SecretStoreError, ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path in {"/api/provider/validate", "/api/provider/configure"}:
                try:
                    body = self.read_json()
                    base_url = str(body.get("base_url", ""))
                    model = str(body.get("model", ""))
                    api_key = str(body.get("api_key", ""))
                    if path.endswith("/validate"):
                        from .providers import OpenAICompatibleProvider
                        candidate = OpenAICompatibleProvider(base_url, model, api_key or brain.config.api_key)
                        result = asyncio.run(candidate.validate())
                        self.json_response({"validation": {"status": "connected", "message": "Connection validated", **result}})
                    else:
                        self.json_response(asyncio.run(brain.configure_provider(
                            base_url,
                            model,
                            api_key,
                            persist_settings=bool(body.get("persist_settings", True)),
                            remember_key=bool(body.get("remember_key", False)),
                        )))
                except (ProviderValidationError, SecretStoreError, ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
            if path == "/api/provider/demo":
                self.json_response(brain.use_demo_provider())
                return
            if path == "/api/conversation/reset":
                try:
                    body = self.read_json()
                    brain.reset_conversation(str(body.get("conversation_id", "default")))
                    self.json_response({"ok": True})
                except (ValueError, json.JSONDecodeError) as exc:
                    self.json_response({"error": str(exc)}, 400)
                return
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
                conversation_id = str(body.get("conversation_id", "default"))
                project_id = str(body.get("project_id", ""))
                owner_id = str(body.get("owner_id", "local-user"))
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
                async for event in brain.stream(
                    text,
                    conversation_id,
                    project_id=project_id,
                    owner_id=owner_id,
                ):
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
