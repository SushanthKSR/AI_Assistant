# Stateful Coding Brain Behavior Report

- Recorded: 2026-10-06
- Scenario result: **PASS — 15/15 behavioral checks**
- Full regression result: **PASS — 47/47 tests**

## Scenario

The test models a user returning to a non-trivial checkout project. It verifies
that the assistant can inspect and test code, retain a coding checkpoint, manage
personal preferences, promote useful knowledge, replace a time-sensitive fact,
keep an agent identity stable, reflect on experience, move selected memory to a
new namespace, and recover the state after the application restarts.

The coding portion uses an isolated temporary Git repository. It never changes a
real user project and removes its fixture after the run.

## User-visible behaviors tested

| Area | Result | Evidence |
|---|---|---|
| Capability routing | PASS | Coding was active while unfinished domains remained unavailable. |
| Consent controls | PASS | Optional providers were explicitly enabled; GitHub delivery remained disabled. |
| Memory pipeline | PASS | Built-in memory, Memo, Mem0, Cognee, and Letta resolved as enabled. |
| Mem0 scoped lifecycle | PASS | Add, search, user isolation, update history, and forget all behaved correctly. |
| Memo cross-session resume | PASS | A project checkpoint was recovered without the original session id. |
| Cognee knowledge promotion | PASS | Session research became durable project knowledge with source provenance. |
| Graphiti temporal truth | PASS | The current owner replaced the old owner while both validity records remained queryable. |
| Letta persistent identity | PASS | Agent state crossed conversations and did not leak to a different agent. |
| Hindsight reflection | PASS | Decisions and experiences produced a reflection linked to its source memories. |
| OpenMemory portability | PASS | A scoped export imported into a new user/project/agent namespace with provenance. |
| Coding session | PASS | An isolated Git worktree was created; review and GitHub PR delivery were optional. |
| Tools and command policy | PASS | Repository search and trusted tests succeeded without shell execution. |
| Reverse engineering | PASS | The consent-gated REA JSON command boundary was built and parsed correctly. |
| Orchestration | PASS | Recall, file routing, contextual chat, streaming, and telemetry completed. |
| Restart continuity | PASS | Coding sessions, choices, checkpoints, agent state, and temporal facts survived restart. |

## Scope and isolation used

Every stateful record carries explicit `user_id`, `project_id`, `agent_id`, and
`session_id` fields. Tests prove that another user cannot read a Mem0 record and
that another agent cannot inherit Letta state. Session ids can be omitted during
later recall so a user can resume work without starting from zero.

## What ran for real

- SQLite-backed create, retrieve, search, update, soft-delete, and restart persistence.
- User, project, agent, and session scoping.
- Temporal fact supersession with `valid_from` and `valid_to` history.
- Source ids for knowledge promotion, reflection, and portable imports.
- JSON namespace export/import.
- A temporary Git repository, commit, worktree, repository search, and Python tests.
- Stored consent choices, including a disabled GitHub pull-request option.

## Integration boundary

This run verifies the application's normalized local behavioral contract. It
does **not** claim that separate Mem0, Cognee, Graphiti, Letta, Hindsight, Memo,
or OpenMemory servers were installed or contacted. Their upstream adapters and
databases remain the next integration layer. REA also used a deterministic
external-executable response while exercising the real consent, command, and
JSON parsing boundaries.

## Reproduce

```bash
PYTHONPATH=src python3 -m aibrain.cli --config brain.yaml scenario
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The same scenario is available in the application under **Diagnostics → Run
behavior scenario**.

## Saved artifacts

- Human-readable report: `reports/complex_coding_scenario.md`
- Machine-readable result: `reports/complex_coding_scenario.json`
- Behavioral implementation: `src/aibrain/stateful_memory.py`
- Integrated scenario: `src/aibrain/scenario.py`
- Focused regressions: `tests/test_stateful_memory.py`
- End-to-end regression: `tests/test_system_scenario.py`
