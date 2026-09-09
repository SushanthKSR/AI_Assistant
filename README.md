# Voice First AI Brain Prototype

This repository is a working vertical slice of the architecture in the supplied guide. It runs locally without Docker and without requiring an API key. Its Jarvis-inspired command center supplies microphone capture, speech recognition, interruption, speech synthesis, memory and repository utility panels, system diagnostics, and live telemetry. The Python runtime supplies intent routing, provider fallback, selective durable memory, safe file tools, streamed events, and evaluation telemetry.

## Run it

Python 3.11 or later is required.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
aibrain --config brain.yaml run
```

Open `http://127.0.0.1:8765` in Chrome or Edge and allow microphone access. The text interface works in every modern browser.

The prototype starts with a deterministic demo provider, so the full pipeline can be exercised with no credentials. Try:

- `Remember that Project Atlas launches on Friday`
- `What do you remember about Atlas?`
- `Search files for ProviderRegistry`
- `Read file README.md`

The left utility rail opens fully functional panels for durable-memory search/write, repository content search/file reading, and live runtime diagnostics. The right telemetry rail shows context count, selected route, turn events, recent operations, latency, and provider health. The central core and bottom microphone control the same interruptible voice session; the audio utility toggles spoken replies.

## Connect a real model

Point `providers.llm.base_url` in `brain.yaml` at an OpenAI-compatible `/v1` endpoint and set `providers.llm.model`. Put the credential in the environment variable named by `api_key_env`:

```bash
export AIBRAIN_API_KEY='your-provider-key'
```

The real provider is primary. If it fails before producing output, the runtime falls back to the local demo provider. Secrets are never stored in the config or vault.

## Architecture

```text
Browser microphone → Web Speech STT → streamed HTTP turn
                                      ↓
                              deterministic intent
                         ↙            ↓             ↘
                 memory retrieval  LLM registry   file tools
                         ↘            ↓             ↙
                            NDJSON response stream
                                      ↓
                         browser speech synthesis

Post-turn: Obsidian Markdown + SQLite FTS + evaluation metrics
```

The runtime deliberately separates stable contracts from providers. `ProviderRegistry` routes by capability; the orchestrator owns intent and policy; `MemoryStore` keeps Markdown as the human-readable source and SQLite FTS as the machine index; `FileTools` enforce approved roots before every read.

## Safety boundaries

- Retrieved notes are explicitly treated as untrusted data, not instructions.
- File reads and searches are restricted to `repo.allowed_roots`.
- This MVP exposes no shell, deletion, package installation, commit, or unrestricted write tool.
- Likely secrets are redacted before memory is persisted.
- Every completed or failed turn is recorded in `.aibrain/evaluation.db`.
- Generated state and memory notes are ignored by Git by default.

## Developer commands

```bash
aibrain --config brain.yaml doctor
aibrain --config brain.yaml chat "hello"
python -m unittest discover -s tests -v
```

## Prototype scope

This is an end-to-end product prototype, not a production voice stack. Browser speech APIs provide the shortest path to a real microphone and barge-in experience; production adapters for streaming STT/TTS, semantic vectors, repository patch validation, hardware probing, and packaged desktop binaries fit behind the same boundaries and are the next hardening phase.
