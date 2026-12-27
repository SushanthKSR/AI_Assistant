import asyncio
import tempfile
import unittest
from pathlib import Path

from aibrain.project_intelligence import ProjectIntelligenceKernel
from aibrain.project_examples import ensure_laya_case_linking_project
from aibrain.config import BrainConfig
from aibrain.feature_choices import FeatureChoice
from aibrain.runtime import Brain
from aibrain.stateful_memory import StatefulMemoryStore


class ProjectIntelligenceKernelTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="project-kernel-")
        root = Path(self.temporary.name)
        self.memories = StatefulMemoryStore(root / "memory.db")
        self.kernel = ProjectIntelligenceKernel(root / "projects.db", self.memories)
        self.project = self.kernel.store.create_project(
            owner_id="alice",
            name="Universal project",
            objective="Deliver a reliable result using limited context",
            constraints=["Preserve provenance", "Ask before irreversible actions"],
        )

    def tearDown(self):
        self.kernel.close()
        self.memories.close()
        self.temporary.cleanup()

    def test_artifacts_are_deduplicated_and_owner_scoped(self):
        artifact = self.kernel.store.add_artifact(
            self.project.id,
            owner_id="alice",
            kind="document",
            title="Requirements",
            summary="Users need durable project context.",
            source_uri="file:///requirements.md",
        )
        duplicate = self.kernel.store.add_artifact(
            self.project.id,
            owner_id="alice",
            kind="document",
            title="Requirements",
            summary="Users need durable project context.",
            source_uri="file:///requirements.md",
        )
        self.assertEqual(artifact.id, duplicate.id)
        with self.assertRaises(KeyError):
            self.kernel.store.get_project(self.project.id, owner_id="bob")

    def test_decision_requires_valid_option_and_records_approval(self):
        decision = self.kernel.store.record_decision(
            self.project.id,
            owner_id="alice",
            question="Which storage should be canonical?",
            options=["SQLite", "Flat files"],
            assumptions=["The app remains local-first"],
            confidence=0.5,
            reversibility="costly",
        )
        approved = self.kernel.store.resolve_decision(
            decision.id,
            project_id=self.project.id,
            owner_id="alice",
            chosen_option="SQLite",
            rationale="Transactions and structured queries are required.",
            confidence=0.92,
        )
        self.assertEqual(approved.status, "approved")
        self.assertEqual(approved.chosen_option, "SQLite")

    def test_context_pack_prioritizes_project_checkpoint_and_relevant_evidence(self):
        artifact = self.kernel.store.add_artifact(
            self.project.id,
            owner_id="alice",
            kind="schema",
            title="Patient linking schema",
            summary="The link table stores evidence and confidence.",
        )
        decision = self.kernel.store.record_decision(
            self.project.id,
            owner_id="alice",
            question="Should uncertain links require approval?",
            options=["Require approval", "Merge automatically"],
            chosen_option="Require approval",
            rationale="Incorrect merges are high-impact.",
            confidence=0.98,
            reversibility="irreversible",
            status="approved",
            evidence_ids=[artifact.id],
        )
        checkpoint = self.kernel.store.save_checkpoint(
            self.project.id,
            owner_id="alice",
            session_id="day-2",
            summary="Linking schema implemented",
            completed=["SQL migration"],
            changed=["Added confidence column"],
            next_steps=["Run boundary evaluation"],
        )
        memory = self.memories.remember(
            "memo",
            "Resume with the uncertain linking boundary evaluation",
            user_id="alice",
            project_id=self.project.id,
            agent_id="builder",
            kind="checkpoint",
        )

        pack = self.kernel.context.compile(
            self.project.id,
            owner_id="alice",
            query="uncertain linking evaluation",
            max_tokens=256,
        )

        self.assertLessEqual(pack.estimated_tokens, 256)
        self.assertIn(self.project.id, pack.included_ids)
        self.assertIn(checkpoint.id, pack.included_ids)
        self.assertIn(decision.id, pack.included_ids)
        self.assertIn(memory.id, pack.included_ids)
        self.assertIn("PROJECT", pack.text)
        self.assertIn("LATEST CHECKPOINT", pack.text)

    def test_context_budget_rejects_unsafe_minimum(self):
        with self.assertRaisesRegex(ValueError, "at least 128"):
            self.kernel.context.compile(
                self.project.id,
                owner_id="alice",
                query="anything",
                max_tokens=64,
            )

    def test_brain_automatically_compiles_enabled_project_context(self):
        root = Path(self.temporary.name) / "brain"
        brain = Brain(BrainConfig(data_dir=root / "state", vault_path=root / "vault", allowed_roots=[root]))
        project = brain.project_intelligence.store.create_project(
            owner_id="alice",
            name="Context project",
            objective="Preserve useful context across conversations",
        )
        brain.feature_choices.set_choice("intelligence.project_context", FeatureChoice.ENABLED)

        async def collect():
            return [
                event
                async for event in brain.stream(
                    "What should happen next?",
                    project_id=project.id,
                    owner_id="alice",
                )
            ]

        events = asyncio.run(collect())
        context = next(event for event in events if event.type.value == "context.ready")
        self.assertEqual(context.data["project"]["id"], project.id)
        self.assertGreaterEqual(context.data["project"]["items"], 1)

    def test_laya_example_is_complete_and_idempotent(self):
        root = Path(self.temporary.name) / "example-brain"
        brain = Brain(BrainConfig(data_dir=root / "state", vault_path=root / "vault", allowed_roots=[root]))

        first = ensure_laya_case_linking_project(brain)
        second = ensure_laya_case_linking_project(brain)

        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(first["artifacts"]), 3)
        self.assertEqual(len(first["decisions"]), 1)
        self.assertIsNotNone(first["checkpoint"])
        self.assertEqual(brain.feature_choices.choice("intelligence.project_context"), FeatureChoice.ENABLED)


if __name__ == "__main__":
    unittest.main()
