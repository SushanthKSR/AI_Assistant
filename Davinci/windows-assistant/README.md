# Northstar — your personal developer workspace

A small, self-contained code package with a browser interface and a Python local
server. Edit code, sketch ideas, keep notes, use developer utilities, and connect
hosted models through your own OpenRouter key whenever you want.

No local model, npm install, pip install, build step, CDN, or third-party Python
package is required. You need **Python 3.11+** and a modern browser. Node.js is
only needed to run the JavaScript tests, not to use the app.

## Start

Extract the ZIP, then open a terminal in the `northstar` folder:

```sh
python3 serve.py
```

On Windows:

```powershell
py -3 serve.py
```

Open **http://127.0.0.1:8765**. Keep the terminal running. Ctrl+C stops the server.
`start.command` (Mac) and `start.bat` (Windows) are included as convenience launchers.
If the port is in use, stop the previous Northstar server first. The browser does
not open automatically. The server listens only on the local loopback interface.

From the original Davinci checkout, run `python3 windows-assistant/serve.py`.
The rest of Davinci is independent and is not included in the ZIP.

## What's included

| Tool | What works |
| --- | --- |
| Code | Multiple text files, line numbers, Tab indentation, new/rename/remove, imports, file downloads, HTML/CSS/JavaScript preview |
| Draw | Freehand pen, line, rectangle, ellipse, colors, stroke width, undo/redo, PNG export |
| Notebook | Plain-text/Markdown editing, Markdown download, task list |
| Utilities | JSON format/minify/validate, Unicode Base64, URL encoding, line-based text comparison |
| Voice | Browser dictation, live transcript, language selection, Stop/Cancel, review before Send |
| Copilot | OpenRouter text chat, model ID selection, optional catalog loading, active-file attachment, code-block copying and adding as a new file |
| Workspace | Local autosave, complete JSON export/import, configurable output-token limit |
| Simulator | The earlier Notes/Files/Mail approval demo at `/simulator` |

## Connect OpenRouter later

1. Open **Connect a model** or **Connection settings**.
2. Paste your own OpenRouter API key and choose **Use this key**. This stores it
   locally in server memory; it does not validate the key or call a model.
3. The default is `openrouter/free`. Use **Use free model** to select it again,
   or enter an exact text/chat model ID (`provider/model-id`). Click **Models** to
   fetch the current catalog and type to search its suggestions.
4. Write a message. Check **Attach active file** only if you want to include the
   selected file. Click **Send** (or Ctrl/Cmd+Enter).
5. Use **Copy** or **Add as file** on a returned code block. Replies never execute
   themselves or overwrite a workspace file.

Alternatively, set `OPENROUTER_API_KEY` in the server process environment before
starting. The app does not automatically read a `.env` file. Keys entered in the
UI take precedence for that browser session. **Disconnect** removes the UI key
and disables the environment key for that session. Starting a new browser session
can make the environment key available again; remove the environment variable to
turn that off completely.

The adapter uses OpenRouter's `POST /api/v1/chat/completions`, Bearer authentication,
and `GET /api/v1/models` on the fixed `https://openrouter.ai` origin. See the
[OpenRouter quickstart](https://openrouter.ai/docs/quickstart) and
[model catalog documentation](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties).

Hosted calls require internet and may consume your OpenRouter credits. Model
access, retention, and pricing depend on OpenRouter and the selected provider.
The output-token setting is a limit on response length, not a spending cap.

### Quick free-model test

In connection settings, enter your key, click **Use this key**, then **Test free
model**. This sends a fixed greeting through `openrouter/free` with a 256-token
output limit. It never includes workspace files, your existing chat, or the model
ID currently selected in the chat panel. The result shows the model that answered
and its response. A free route still needs an API key and is subject to account
limits and model availability. There is no automatic fallback to a paid model.
See [OpenRouter's free router documentation](https://openrouter.ai/docs/guides/routing/routers/free-router).

## Voice dictation

1. Open the workspace in a browser with Web Speech recognition support. Chrome
   is a practical option; embedded browsers and some Chromium builds may expose
   no API or have no usable speech service. The app reports unsupported browsers
   and service errors instead of pretending to listen.
2. Choose a dictation language next to **Dictate** (English India/US/UK, Hindi,
   or Spanish).
3. Click **Dictate**, read the speech-service disclosure, and choose **Start
   microphone**. Allow microphone access in the browser and operating system if
   prompted. No microphone starts on page load.
4. Speak after **Listening** appears. The live transcript is shown below the
   controls. Click **Stop** to finish and append recognized text to your existing
   prompt. Edit it before pressing **Send**.
5. **Cancel** or Escape discards the current dictation and preserves the previous
   prompt. Switching away from the page also cancels. A session stops after 60
   seconds; it never restarts itself or sends a model request automatically.

Dictation itself does not require an OpenRouter key. It uses the browser's Web
Speech service, which may send microphone audio to its speech provider and may
require internet. Northstar does not record, store, or upload raw audio; the Python
server receives only the text you explicitly send. No local speech model or new
speech API key is installed. See the [browser API documentation](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition).

This is **voice-to-text input**, not always-on voice control or spoken replies.
If you see a permission error, allow this origin in browser microphone settings
and allow your browser in OS microphone settings. If the API is unavailable,
open the same localhost URL in a supported browser. Typed input always remains
available. For an end-to-end test, say: “Write a Python function that adds two
numbers,” review the transcript, and Send with `openrouter/free` selected.

## Data and persistence

- Files, drawings, notes, tasks, the model ID, and output limit are stored in this
  browser's local storage for this exact origin. They are not encrypted. Clearing
  browser data removes them. Different browsers or `localhost` vs `127.0.0.1`
  have separate storage. Keep one workspace tab open to avoid last-write conflicts.
- **Export workspace** saves all project content as JSON. Import validates the
  structure and asks before replacing the current project. Export regularly;
  browser storage is a convenience, not a backup system.
- Editing imported files changes browser copies, not the original disk files.
  Download individual files to use them outside Northstar.
- API keys are excluded from browser storage, project exports, source files,
  chat requests to the frontend, and logs. UI keys live in server memory and are
  associated with an HttpOnly, SameSite session cookie. They are removed on
  disconnect, server restart, or session expiration (24 hours idle, cleaned on
  the next server request). Browser session restoration may preserve a session
  cookie; use Disconnect when finished on a shared machine.
- Chat history lives only in page memory, is not included in workspace exports,
  and disappears on reload or **New**. Each Send transmits the conversation so
  far plus any newly attached file to OpenRouter and its selected provider.
- Nothing calls OpenRouter on page load. **Models** fetches the catalog; **Send**
  sends a model request. Connecting a key itself stays local.
- The server exposes only an allowlist of UI assets. It does not expose your
  filesystem, run shell commands, or provide a terminal endpoint. API writes
  require a same-origin request, session cookie, and CSRF token. Redirects and
  environment proxies are disabled for provider requests.

## Code preview and current limits

**Preview HTML** uses the selected HTML file, or the first HTML file in the
workspace, plus files named exactly `style.css` and `main.js`. It strips external
script and stylesheet references and renders in an iframe with `sandbox="allow-scripts"`
without same-origin access. A restrictive preview CSP blocks fetches, external
subresources, nested frames, and form submissions. Inline JavaScript can run only
inside this frame. Preview your own trusted code: this is not a hardened runtime
for hostile code or CPU exhaustion, and the sandbox is not a network firewall
against every possible navigation trick.

The editor handles text in any language, but **only browser HTML/CSS/JavaScript
has an execution preview**. There is no Python/Node process runner, package
manager, terminal, Git client, language server, autocomplete, or syntax highlighter.
The drawing tool is manual; images are not sent to models. Native Windows desktop control and spoken replies remain unimplemented. This is a portable browser-based
source package, not a signed Windows executable or installer.

Project limits: 100 files, 2 million total file characters, 200,000 notebook
characters, 200 tasks, 2,000 drawing strokes within a 2-million-character drawing
serialization limit. Local browser storage may fill sooner; errors are shown and
exports remain available. Text comparison supports 500 lines per side. Chat
supports at most 30 messages / 100,000 characters with a 90-second provider timeout.
Closing the page does not guarantee cancellation of an already submitted model
request or its charges. No automatic retries are made.

## Source map

- `serve.py`: asset server, local sessions, API routes.
- `provider.py`: OpenRouter request validation and HTTP adapter.
- `workspace.html`, `workspace.css`, `workspace.mjs`: developer workspace UI.
- `developer-core.mjs`: workspace schema, utilities, diff logic.
- `drawing.mjs`: canvas drawing and export.
- `voice.mjs`: browser speech lifecycle, final transcripts, cancellation, and timeouts.
- `index.html`, `style.css`, `app.mjs`, `core.mjs`: original simulator.
- `tests/`: provider/server and core behavior tests.
- `package.py`: builds a source ZIP from an explicit allowlist (no credentials or caches).

## Verification

From this folder:

```sh
node --test tests/core.test.mjs tests/developer.test.mjs tests/voice.test.mjs
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

The server tests open a temporary loopback port and mock the OpenRouter adapter;
they never spend credits. Verified during development: 24 JavaScript checks and
13 Python checks; browser checks for code creation/persistence, interactive HTML
preview, drawing/undo, JSON formatting, and connection settings. The OpenRouter
request/response path is tested with mocked responses. Speech lifecycle checks
use a fake browser recognizer; they do not prove microphone hardware or a browser
speech service works. **A live OpenRouter call, real microphone transcription,
and execution on a Windows machine still require the user’s environment and key.**

To rebuild the distributable:

```sh
python3 package.py
```

This writes `dist/northstar-developer-workspace.zip` inside this source folder.
