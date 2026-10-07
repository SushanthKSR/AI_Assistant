# AI Brain: New User Guide

## What AI Brain is

AI Brain is a local-first assistant for long-running projects. It keeps project
goals, source artifacts, decisions, checkpoints, and selected memories separate
so later conversations can continue with strong context without loading the
entire project into every prompt.

The user remains responsible for high-impact decisions. The brain organizes
evidence and continuity; it does not silently approve, merge, train, publish, or
share sensitive work.

## First-time setup

1. Open **Connections**. Keep the free demo provider while exploring, or add an
   OpenAI-compatible model endpoint. API keys are optional and should be stored
   only through the operating-system credential vault.
2. Open **Preferences**. Every optional feature has three modes:
   **Ask every time**, **Enabled**, or **Disabled**.
3. For a new project, enable **Project context compiler**. Enable **Decision
   support** and **Automatic project checkpoints** when the project benefits
   from multi-day continuity.
4. Keep GitHub pull requests, network access, model training, destructive
   operations, and cross-agent sharing disabled or ask-first until needed.

## Start a project well

Give the assistant five things:

1. A short project name.
2. One measurable objective.
3. Important constraints, including privacy, cost, deadline, and quality.
4. The initial artifacts: documents, repositories, datasets, schemas, or models.
5. What requires approval and what may happen automatically.

Example:

> Create a project called Laya Case Intelligence. The goal is to separate and
> link cases across attachments while preserving page-level evidence. Never
> merge uncertain cases or add training examples without approval. Reading,
> local search, and tests may run automatically.

## Work through normal conversation

Ask in ordinary language. The brain should compile a small context pack from the
current objective, constraints, approved decisions, latest checkpoint, relevant
artifacts, and selected memories. It retrieves deeper sources only when needed.

Useful requests include:

- “What changed since the last checkpoint?”
- “Show the evidence for this decision.”
- “What assumptions are still unverified?”
- “Compare these options and tell me what requires approval.”
- “Resume the last unfinished step.”
- “Prepare a checkpoint before we stop.”

## Record decisions deliberately

A strong decision contains:

- The exact question.
- Realistic alternatives.
- Evidence and source references.
- Assumptions and unknowns.
- Confidence.
- Whether the action is reversible, costly, or irreversible.
- The selected option and rationale.
- The eventual outcome.

Do not promote tentative conversation into an approved decision. For medical,
financial, legal, privacy-sensitive, destructive, or externally published work,
require qualified human review.

## End every work period with a checkpoint

Before stopping, ask the assistant to save:

- What was completed.
- What changed in code, data, schema, or models.
- Current blockers.
- The exact next steps.
- Any tests or evaluations that passed or failed.

The next conversation should begin by restoring this checkpoint rather than
replaying old chat history.

## Use memory efficiently

- **Mem0:** user preferences and stable personalization.
- **Memo:** the unfinished task and cross-session coding resume.
- **Cognee:** accepted, reusable project knowledge.
- **Graphiti:** facts and relationships that change over time.
- **Letta:** persistent state for a particular agent role.
- **Hindsight:** lessons derived from reviewed outcomes.
- **OpenMemory:** explicit transfer between approved environments.

Do not save everything. Save stable facts, approved decisions, reusable lessons,
and actionable checkpoints. Keep raw documents as artifacts with references.

## Model training projects

Treat a model such as Laya as a versioned artifact, not as memory. Keep separate
versions of the dataset, code, configuration, evaluation set, metrics, and model.
Conversation may produce candidate examples, but only reviewed examples should
enter training. Compare a candidate model against a locked evaluation set and
require approval before promotion.

## Daily quality checklist

- Is the current objective still correct?
- Are new artifacts registered with provenance?
- Are facts separated from assumptions?
- Are contradictions visible instead of overwritten?
- Are important decisions recorded with evidence?
- Is the context pack focused rather than exhaustive?
- Are high-impact actions waiting for approval?
- Is there a current checkpoint with a concrete next step?

## Where information is stored

Project manifests, artifacts, decisions, and checkpoints are stored locally in
the project intelligence database inside the AI Brain data directory. Stateful
memory uses a separate local database. Durable human-readable memories remain in
the vault. Credentials are never stored in those databases; remembered API keys
use the operating-system credential vault.

Open **Projects → Project intelligence** to inspect saved objectives, artifacts,
decisions, constraints, checkpoints, blockers, and next steps. Open
**Preferences** to change what the assistant may use.
