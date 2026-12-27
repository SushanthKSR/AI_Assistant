from __future__ import annotations

from .feature_choices import FeatureChoice
from .runtime import Brain


def ensure_laya_case_linking_project(brain: Brain, *, owner_id: str = "local-user") -> dict[str, object]:
    """Create the reusable Laya example once and return its visible summary."""
    store = brain.project_intelligence.store
    for project in store.projects(owner_id=owner_id):
        if project.metadata.get("example_key") == "laya-case-linking":
            return store.project_summary(project.id, owner_id=owner_id)

    project = store.create_project(
        owner_id=owner_id,
        name="Laya Case Intelligence",
        objective=(
            "Separate and link complex cases across attachments and pages, improve Laya safely, "
            "and preserve enough evidence to resume work over multiple days."
        ),
        constraints=(
            "Never merge high-impact cases without explicit approval",
            "Keep page-level provenance for every extracted fact",
            "Only reviewed examples may enter a training dataset",
            "Keep context packs within the configured token budget",
        ),
        metadata={"example_key": "laya-case-linking", "domain": "generalized-case-linking"},
    )
    source = store.add_artifact(
        project.id,
        owner_id=owner_id,
        kind="document_bundle",
        title="Example multi-case attachment bundle",
        summary=(
            "Two provisional cases distributed across separate attachments and non-adjacent pages; "
            "each extracted statement retains a page locator."
        ),
        source_uri="demo://attachments/case-bundle",
        metadata={"pages": 18, "provisional_cases": 2, "synthetic": True},
    )
    schema = store.add_artifact(
        project.id,
        owner_id=owner_id,
        kind="sql_schema",
        title="Case-link evidence schema",
        summary=(
            "Stores provisional case ids, entity links, source pages, confidence, reviewer status, "
            "and the Laya model version that produced each candidate."
        ),
        source_uri="demo://database/case-link-schema",
        metadata={"tables": ["cases", "evidence", "link_candidates", "reviews"]},
    )
    model = store.add_artifact(
        project.id,
        owner_id=owner_id,
        kind="model",
        title="Laya baseline model",
        summary=(
            "Versioned candidate-linking model. Predictions include confidence and evidence ids; "
            "training promotion requires evaluation against a locked test set."
        ),
        source_uri="demo://models/laya/baseline",
        metadata={"stage": "baseline", "training_policy": "reviewed_examples_only"},
    )
    store.record_decision(
        project.id,
        owner_id=owner_id,
        question="How should uncertain case links be handled?",
        options=("Require human approval", "Merge automatically", "Discard uncertain links"),
        chosen_option="Require human approval",
        rationale="A false merge is high-impact and difficult to reverse after downstream use.",
        assumptions=("Reviewers can inspect page-level evidence",),
        evidence_ids=(source.id, schema.id, model.id),
        confidence=0.97,
        reversibility="irreversible",
        status="approved",
    )
    store.save_checkpoint(
        project.id,
        owner_id=owner_id,
        session_id="day-1",
        summary="General project structure and safe Laya decision boundary established",
        completed=("Registered source bundle", "Defined evidence schema", "Recorded approval policy"),
        changed=("Moved from domain-specific notes to the generalized project kernel",),
        blockers=("Real attachments and reviewed labels are not connected yet",),
        next_steps=(
            "Ingest real attachments after user selection",
            "Create a locked evaluation set",
            "Register the first real Laya model version",
        ),
    )
    brain.stateful_memory.remember(
        "memo",
        "Resume Laya Case Intelligence by connecting reviewed attachments and creating the locked evaluation set",
        user_id=owner_id,
        project_id=project.id,
        agent_id="project-orchestrator",
        session_id="day-1",
        kind="checkpoint",
    )
    brain.feature_choices.set_choice("intelligence.project_context", FeatureChoice.ENABLED)
    brain.feature_choices.set_choice("intelligence.decision_support", FeatureChoice.ENABLED)
    brain.feature_choices.set_choice("intelligence.automatic_checkpoints", FeatureChoice.ENABLED)
    return store.project_summary(project.id, owner_id=owner_id)
