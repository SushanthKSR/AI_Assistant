import json
import tempfile
import unittest
from pathlib import Path

from aibrain.stateful_memory import StatefulMemoryStore


class StatefulMemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="aibrain-stateful-")
        self.path = Path(self.temporary.name) / "stateful.db"
        self.store = StatefulMemoryStore(self.path)

    def tearDown(self):
        self.store.close()
        self.temporary.cleanup()

    def test_mem0_lifecycle_is_user_scoped_and_keeps_update_history(self):
        memory = self.store.remember("mem0", "Prefers dark mode", user_id="alice")

        self.assertEqual(len(self.store.search("dark mode", user_id="alice", provider="mem0")), 1)
        self.assertEqual(self.store.search("dark mode", user_id="bob", provider="mem0"), [])
        with self.assertRaises(KeyError):
            self.store.get(memory.id, user_id="bob")

        updated = self.store.update(memory.id, "Prefers light mode", user_id="alice")
        self.assertEqual(updated.metadata["history"][0]["content"], "Prefers dark mode")
        self.store.forget(memory.id, user_id="alice")
        self.assertEqual(self.store.search("light mode", user_id="alice", provider="mem0"), [])

    def test_graphiti_fact_key_preserves_temporal_history(self):
        old = self.store.remember(
            "graphiti", "Alice owns checkout", user_id="alice", project_id="shop",
            fact_key="checkout-owner", valid_from="2026-01-01T00:00:00+00:00",
        )
        new = self.store.remember(
            "graphiti", "Bob owns checkout", user_id="alice", project_id="shop",
            fact_key="checkout-owner", valid_from="2026-02-01T00:00:00+00:00",
        )

        current = self.store.search("owns checkout", user_id="alice", provider="graphiti")
        history = self.store.search("owns checkout", user_id="alice", provider="graphiti", include_history=True)
        self.assertEqual([item.id for item in current], [new.id])
        self.assertEqual({item.id for item in history}, {old.id, new.id})
        self.assertEqual(next(item for item in history if item.id == old.id).valid_to, "2026-02-01T00:00:00+00:00")

    def test_state_survives_restart_and_agent_scope_isolated(self):
        memory = self.store.remember(
            "letta", "Verify every change", user_id="alice", project_id="shop",
            agent_id="coder", session_id="conversation-1", kind="agent_state",
        )
        restarted = StatefulMemoryStore(self.path)

        found = restarted.search(
            "verify change", user_id="alice", provider="letta", project_id="shop", agent_id="coder",
        )
        self.assertEqual([item.id for item in found], [memory.id])
        self.assertEqual(
            restarted.search("verify change", user_id="alice", provider="letta", project_id="shop", agent_id="reviewer"),
            [],
        )
        restarted.close()

    def test_export_import_moves_memories_to_an_explicit_new_scope(self):
        source = self.store.remember(
            "memo", "Continue checkout tests", user_id="alice", project_id="shop", agent_id="coder",
        )
        payload = self.store.export_namespace(user_id="alice", project_id="shop", agent_id="coder")
        self.assertEqual(json.loads(payload)["version"], 1)

        self.store.import_namespace(payload, user_id="portable-user", project_id="copy", agent_id="copy-agent")
        imported = self.store.search(
            "checkout tests", user_id="portable-user", provider="openmemory",
            project_id="copy", agent_id="copy-agent",
        )
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0].metadata["source_id"], source.id)


if __name__ == "__main__":
    unittest.main()
