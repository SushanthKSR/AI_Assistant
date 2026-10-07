from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .events import EventType
from .runtime import Brain
from .scenario import run_complex_coding_scenario
from .notes_scenario import run_notes_app_scenario
from .server import serve


EXAMPLE_CONFIG = """runtime:
  host: 127.0.0.1
  port: 8765
  data_dir: .aibrain
  max_history_messages: 12
  max_history_chars: 12000
memory:
  vault_path: vault
  max_context_chars: 6000
  write_threshold: 0.82
repo:
  allowed_roots:
    - .
providers:
  llm:
    base_url: ""
    model: demo
    api_key_env: AIBRAIN_API_KEY
  stt:
    base_url: ""
    model: whisper-1
    api_key_env: AIBRAIN_STT_API_KEY
"""


def main() -> None:
    parser = argparse.ArgumentParser(prog="aibrain", description="Voice-first AI brain runtime")
    parser.add_argument("--config", help="Path to brain.yaml or JSON config")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", help="Start the local voice UI")
    sub.add_parser("doctor", help="Check runtime configuration")
    sub.add_parser("init", help="Create brain.yaml and local data folders")
    sub.add_parser("scenario", help="Run the isolated complex coding scenario")
    sub.add_parser("notes-scenario", help="Run the stateful notes application scenario")
    chat = sub.add_parser("chat", help="Send one text turn")
    chat.add_argument("message")
    args = parser.parse_args()

    if args.command == "init":
        target = Path(args.config or "brain.yaml")
        if target.exists():
            raise SystemExit(f"Refusing to overwrite {target}")
        target.write_text(EXAMPLE_CONFIG, encoding="utf-8")
        Brain.from_config(str(target))
        print(f"Created {target}, .aibrain/, and vault/")
        return
    if args.command == "scenario":
        result = run_complex_coding_scenario()
        print(json.dumps(result, indent=2))
        return
    if args.command == "notes-scenario":
        result = run_notes_app_scenario()
        print(json.dumps(result, indent=2))
        return
    brain = Brain.from_config(args.config)
    if args.command == "doctor":
        provider = asyncio.run(brain.validate_configured_provider())
        print(json.dumps({"provider": provider, "roots": [str(p) for p in brain.config.allowed_roots], "vault": str(brain.config.vault_path), "metrics": brain.evaluation.summary()}, indent=2))
        if provider["validation"]["status"] == "error":
            raise SystemExit(1)
    elif args.command == "run":
        serve(brain)
    elif args.command == "chat":
        async def chat_once() -> None:
            async for event in brain.stream(args.message):
                if event.type == EventType.TOKEN:
                    print(event.data["text"], end="", flush=True)
            print()
        asyncio.run(chat_once())


if __name__ == "__main__":
    main()
