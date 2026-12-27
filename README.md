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

Chrome and Edge can use their built-in speech recognition directly. Embedded browsers may report a `network` speech error because that browser service is unavailable. For a local/open-source fallback, open **Setup → Voice transcription** and connect an OpenAI-compatible Whisper endpoint. AI Brain will then record audio with the browser, send it only to that configured endpoint, and submit the returned transcript as the next chat message. Tap the voice control once to record and again to transcribe and send.

The prototype starts with a deterministic demo provider, so the full pipeline can be exercised with no credentials. Try:

- `Remember that Project Atlas launches on Friday`
- `What do you remember about Atlas?`
- `Search files for ProviderRegistry`
- `Read file README.md`

## One-to-one conversations

Each browser tab keeps a private conversation ID for the current session. Successful chat turns are sent back to the model on the next turn, so follow-up questions can refer to earlier messages. **New conversation** clears that session's context without deleting durable memories.

Conversation history is process-local and is not written to disk. `runtime.max_history_messages` and `runtime.max_history_chars` bound how much recent context is sent to the model. Different conversation IDs are isolated, and failed or interrupted replies are not added to history.

The left utility rail opens fully functional panels for durable-memory search/write, repository content search/file reading, and live runtime diagnostics. The right telemetry rail shows context count, selected route, turn events, recent operations, latency, and provider health. The central core and bottom microphone control the same interruptible voice session; the audio utility toggles spoken replies.

## Connect a real model

Point `providers.llm.base_url` in `brain.yaml` at an OpenAI-compatible `/v1` endpoint and set `providers.llm.model`. Put the credential in the environment variable named by `api_key_env`:

```bash
export AIBRAIN_API_KEY='your-provider-key'
```

Then validate the endpoint and credential before starting the UI:

```bash
aibrain --config brain.yaml doctor
aibrain --config brain.yaml run
```

You can also open **System → Model uplink** in the UI, enter an API base URL, model, and optional key, and choose **Validate & Activate**. UI-provided keys live only in the running Python process; they are cleared from the form after each attempt, omitted from API responses and telemetry, and never written to `brain.yaml`, the vault, or the evaluation database. Add the non-secret URL/model to `brain.yaml` and use the named environment variable when you want the connection to survive a restart.

Validation calls the endpoint's `GET /models` route and reports authentication, reachability, latency, and whether the selected model was listed. Activation happens only after validation succeeds. The real provider is then primary; if it fails before producing output, the runtime automatically falls back to the deterministic demo provider. Diagnostics distinguish the preferred provider chain from the provider that actually answered the latest chat turn.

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

### Project Intelligence Kernel

Every domain can use the same persistent project contract: an owner-scoped
manifest, deduplicated artifact registry, structured decision ledger, resumable
checkpoints, and a token-budgeted context compiler. When **Project context
compiler** is enabled in Preferences, a chat request containing a project id
automatically receives a compact pack of the most relevant project state,
approved decisions, recent checkpoint, artifacts, and stateful memories.

The related capabilities remain explicit choices in **Preferences**:

- Project context compiler.
- Decision support.
- Automatic project checkpoints.

The local API exposes project creation, artifact registration, decision
recording, checkpoint creation, and context compilation under `/api/projects`
and `/api/project-context`. Domain models such as Laya can plug into this
contract without changing the memory architecture.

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

## Local notes application

The repository includes a dependency-free notes application used to evaluate
the coding and stateful-memory pipeline with a real product. It supports local
SQLite persistence, autosave, search, tags, pinning, archiving, responsive UI,
and strict per-user storage operations.

```bash
PYTHONPATH=src python3 -m notes_app --port 8770
```

Open `http://127.0.0.1:8770`. To run the combined notes and memory evaluation:

```bash
PYTHONPATH=src python3 -m aibrain.cli --config brain.yaml notes-scenario
```

## Prototype scope

This is an end-to-end product prototype, not a production voice stack. Browser speech APIs provide the shortest path to a real microphone and barge-in experience; production adapters for streaming STT/TTS, semantic vectors, repository patch validation, hardware probing, and packaged desktop binaries fit behind the same boundaries and are the next hardening phase.

## Local voice output

AI Brain defaults to the Apache-2.0 Kokoro-82M voice profile and expects an
OpenAI-compatible local speech service at `http://127.0.0.1:7860/v1`. The
Connections screen lets you change the endpoint, model, and voice. When Kokoro
is not running, spoken replies fall back automatically to the best British-style
voice installed by the operating system, so chat remains usable without a model
download. A compatible local server and setup instructions are available from
[KokoroTTS](https://github.com/hangry-labs/kokoroTTS).
