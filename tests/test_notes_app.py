import tempfile
import unittest
from pathlib import Path

from aibrain.notes_scenario import run_notes_app_scenario
from notes_app import NotesStore


class NotesStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="notes-app-")
        self.path = Path(self.temporary.name) / "notes.db"
        self.store = NotesStore(self.path)

    def tearDown(self):
        self.store.close()
        self.temporary.cleanup()

    def test_note_lifecycle_search_and_restart(self):
        note = self.store.create(
            user_id="alice",
            title="Release plan",
            body="Ship the local notes application",
            tags=["Work", "release", "work"],
        )
        updated = self.store.update(note.id, user_id="alice", pinned=True)
        self.assertEqual(updated.tags, ("release", "work"))
        self.assertEqual(self.store.list(user_id="alice", query="local release"), [updated])

        restarted = NotesStore(self.path)
        self.assertTrue(restarted.get(note.id, user_id="alice").pinned)
        restarted.close()

    def test_notes_are_isolated_by_user(self):
        note = self.store.create(user_id="alice", title="Private")
        self.assertEqual(self.store.list(user_id="bob"), [])
        with self.assertRaises(KeyError):
            self.store.get(note.id, user_id="bob")

    def test_pin_archive_and_delete(self):
        first = self.store.create(user_id="alice", title="First")
        second = self.store.create(user_id="alice", title="Second")
        self.store.update(first.id, user_id="alice", pinned=True)
        self.store.update(second.id, user_id="alice", archived=True)
        self.assertEqual(self.store.list(user_id="alice")[0].id, first.id)
        self.assertEqual(self.store.list(user_id="alice", archived=True)[0].id, second.id)
        self.store.delete(first.id, user_id="alice")
        with self.assertRaises(KeyError):
            self.store.get(first.id, user_id="alice")


class NotesMemoryScenarioTests(unittest.TestCase):
    def test_complete_notes_memory_scenario(self):
        result = run_notes_app_scenario()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["checks_passed"], 10)
        self.assertTrue(all(check["result"] == "PASS" for check in result["checks"]))


if __name__ == "__main__":
    unittest.main()
