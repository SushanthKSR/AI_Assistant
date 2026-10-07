# Notes Application and Stateful Memory Evaluation

- Recorded: 2026-10-06
- Notes scenario: **PASS — 10/10 checks**
- Complete regression suite: **PASS — 51/51 tests**
- Browser workflow: **PASS**

## Product built

A dependency-free local notes application with:

- SQLite WAL persistence.
- Create, edit, autosave, delete, pin, archive, and restore operations.
- Title, body, tag, and multi-term search.
- Per-user storage isolation.
- Responsive, keyboard-accessible browser UI.
- No API key, cloud account, external package, or GitHub review requirement.

## Scenario

The assistant builds a notes product for Alice. The user asks for quiet local
writing, autosave, tags, pinning, search, and archiving. During development the
architecture evolves from planned browser storage to implemented SQLite
persistence. Work pauses and resumes in another coding session. The completed
application and assistant state are then reopened from disk.

## Results

| Area | Result | Observed behavior |
|---|---|---|
| User choices | PASS | Memory features were enabled explicitly; GitHub PR delivery stayed disabled. |
| Notes product | PASS | CRUD, tag search, pin, archive, ordering, and user isolation worked. |
| Mem0 | PASS | Evolving editor preferences retained update history and stayed user-scoped. |
| Memo | PASS | The next coding step was recalled without the original session id. |
| Cognee | PASS | Architecture research became reusable knowledge with provenance. |
| Graphiti | PASS | SQLite superseded localStorage as current truth while history remained available. |
| Letta | PASS | Builder behavior persisted without leaking into a reviewer agent. |
| Hindsight | PASS | A privacy lesson was derived from linked decision and experience records. |
| OpenMemory | PASS | Project context moved into a new namespace with source provenance. |
| Restart | PASS | Notes, tags, pin/archive status, preference, and checkpoint survived restart. |

## Browser acceptance run

The live application was exercised at `http://127.0.0.1:8770`:

1. Created a note named `Memory architecture`.
2. Added `ai` and `architecture` tags.
3. Entered a body describing Mem0, Memo, and Graphiti.
4. Waited for autosave and reloaded the page.
5. Verified the title, body, and normalized tags persisted.
6. Pinned the note.
7. Archived it and verified the Notes/Archive counters changed from `1/0` to `0/1`.
8. Restored it and verified the counters returned to `1/0`.
9. Searched for `Graphiti changing` and found the note.

## Boundary

The app behavior and normalized SQLite memory contracts ran for real. External
Mem0, Memo, Cognee, Graphiti, Letta, Hindsight, and OpenMemory services were not
installed or contacted. This evaluation proves the local product contract and
adapter-facing behavior; upstream service integration remains a separate stage.

## Reproduce

```bash
PYTHONPATH=src python3 -m notes_app --port 8770
PYTHONPATH=src python3 -m aibrain.cli --config brain.yaml notes-scenario
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
