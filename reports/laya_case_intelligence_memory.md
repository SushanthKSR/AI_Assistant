# Laya Case Intelligence — Saved Memory Snapshot

This is a human-readable mirror of the records currently stored by AI Brain.
The application reads the canonical records from SQLite; this file exists so a
person can inspect the structure easily.

## Storage map

| Information | Database | Table |
|---|---|---|
| Project objective and constraints | `.aibrain/project_intelligence.db` | `projects` |
| Documents, schemas, datasets, and models | `.aibrain/project_intelligence.db` | `project_artifacts` |
| Options, evidence, confidence, and approvals | `.aibrain/project_intelligence.db` | `project_decisions` |
| Completed work, blockers, and next steps | `.aibrain/project_intelligence.db` | `project_checkpoints` |
| Cross-session resume memory | `.aibrain/stateful_memory.db` | `stateful_memories` |

## Project manifest

**Name:** Laya Case Intelligence

**Objective:** Separate and link complex cases across attachments and pages,
improve Laya safely, and preserve enough evidence to resume work over multiple
days.

**Constraints:**

- Never merge high-impact cases without explicit approval.
- Keep page-level provenance for every extracted fact.
- Only reviewed examples may enter a training dataset.
- Keep context packs within the configured token budget.

**Domain:** generalized case linking

## Artifact registry

### Example multi-case attachment bundle

- Kind: document bundle
- Source: `demo://attachments/case-bundle`
- Metadata: 18 pages, two provisional cases, synthetic example
- Summary: Two provisional cases distributed across separate attachments and
  non-adjacent pages. Each extracted statement retains a page locator.

### Case-link evidence schema

- Kind: SQL schema
- Source: `demo://database/case-link-schema`
- Tables: `cases`, `evidence`, `link_candidates`, `reviews`
- Summary: Stores provisional case identifiers, entity links, source pages,
  confidence, reviewer status, and the Laya model version that produced each
  candidate.

### Laya baseline model

- Kind: model
- Source: `demo://models/laya/baseline`
- Stage: baseline
- Training policy: reviewed examples only
- Summary: Predictions include confidence and evidence identifiers. Promotion
  requires evaluation against a locked test set.

## Decision ledger

**Question:** How should uncertain case links be handled?

- Options: require human approval; merge automatically; discard uncertain links
- Approved choice: require human approval
- Confidence: 97%
- Reversibility: irreversible
- Rationale: A false merge is high-impact and difficult to reverse after
  downstream use.
- Evidence: the example attachment bundle, SQL evidence schema, and Laya model

## Latest checkpoint

**Summary:** General project structure and safe Laya decision boundary established.

**Completed:**

- Registered the source bundle.
- Defined the evidence schema.
- Recorded the approval policy.

**Changed:**

- Moved from domain-specific notes to the generalized project kernel.

**Blocked:**

- Real attachments and reviewed labels are not connected yet.

**Next steps:**

1. Ingest real attachments after user selection.
2. Create a locked evaluation set.
3. Register the first real Laya model version.

## Cross-session memory

- Provider behavior: Memo
- Kind: checkpoint
- Agent: project orchestrator
- Session: first project day
- Saved content: “Resume Laya Case Intelligence by connecting reviewed
  attachments and creating the locked evaluation set.”

## Why the data is separated

The manifest, evidence, decisions, and checkpoints are structured project state.
The Memo entry is recall state for resuming work. Keeping them separate prevents
a short conversational memory from becoming the canonical project record and
lets the context compiler retrieve only the pieces needed for the current task.
