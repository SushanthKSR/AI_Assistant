# Project Intelligence Kernel Upgrade

- Recorded: 2026-10-08
- Kernel regression tests: **PASS — 6/6**
- Complete regression suite: **PASS — 57/57**
- Running application verification: **PASS**

## Outcome

AI Brain now has a generalized project intelligence layer that is independent
of medical, coding, notes, SQL, or model-training domains. New domain models,
including Laya, can use the same project state and context contract.

## Implemented

- Owner-scoped project manifests with objectives and constraints.
- Deduplicated artifact registry with source locators and content hashes.
- Structured decision ledger with options, evidence references, assumptions,
  confidence, reversibility, approval status, rationale, and outcomes.
- Session checkpoints containing completed work, changes, blockers, and next steps.
- Token-budgeted context compilation across the project, latest checkpoint,
  decisions, artifacts, and normalized stateful memory.
- Query relevance ranking, approved-decision priority, provenance identifiers,
  truncation, and omission telemetry.
- Automatic project-context injection into the existing chat pipeline when the
  user enables it.
- Local API contracts for projects, artifacts, decisions, checkpoints, and
  compiled context packs.
- Three independent permission choices: project context, decision support, and
  automatic checkpoints. All default to `Ask every time`.
- A visible, idempotent `Laya Case Intelligence` example containing three
  artifacts, one approved decision, a checkpoint, blockers, and next steps.
- An in-application new-user guide plus a detailed Markdown handbook.

## Verified behavior

1. Another owner cannot read a project.
2. Re-registering identical evidence returns the existing artifact.
3. Invalid decision options, states, confidence, and reversibility are rejected.
4. Approved decisions retain rationale and confidence.
5. The project and latest checkpoint receive highest context priority.
6. Relevant decisions, artifacts, and memories are selected for the query.
7. The compiled context stays inside its configured token budget.
8. Project-aware chat automatically compiles context when permission is enabled.
9. Context telemetry reports included items, estimated tokens, and omissions.
10. Existing coding, notes, voice, provider, and memory behavior remains passing.

## Architectural boundary

This is the reusable local kernel. Semantic embeddings, learned reranking,
automatic outcome scoring, and external model-training systems are adapter-level
enhancements for later iterations. High-impact actions still require explicit
workflow policy and human approval; the context compiler supplies evidence but
does not make domain decisions by itself.
