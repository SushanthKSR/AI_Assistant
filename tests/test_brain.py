from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from aibrain.config import BrainConfig
from aibrain.events import EventType
from aibrain.runtime import Brain
from aibrain.security import redact_secrets, safe_path


def collect(brain: Brain, text: str):
    async def run():
        return [event async for event in brain.stream(text)]
    return asyncio.run(run())


class BrainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.brain = Brain(BrainConfig(data_dir=self.root / "state", vault_path=self.root / "vault", allowed_roots=[self.root]))

    def tearDown(self):
        self.temp.cleanup()

    def test_chat_streams_and_records_metrics(self):
        events = collect(self.brain, "hello brain")
        self.assertEqual(events[0].type, EventType.TURN_STARTED)
        self.assertTrue(any(e.type == EventType.TOKEN for e in events))
        self.assertEqual(events[-1].type, EventType.DONE)
        self.assertEqual(self.brain.evaluation.summary()["turns"], 1)
        self.assertEqual(self.brain.evaluation.recent()[0]["intent"], "chat")

    def test_explicit_memory_round_trip(self):
        collect(self.brain, "remember that Atlas launches on Friday")
        events = collect(self.brain, "what do you remember about Atlas?")
        text = "".join(e.data.get("text", "") for e in events)
        self.assertIn("Atlas launches on Friday", text)
        self.assertEqual(len(list((self.root / "vault").glob("memory-*.md"))), 1)

    def test_file_tools_are_sandboxed(self):
        (self.root / "note.txt").write_text("needle here", encoding="utf-8")
        result = self.brain.tools.search("needle")
        self.assertIn("note.txt:1", result.content)
        with self.assertRaises(PermissionError):
            safe_path("/etc/passwd", [self.root])

    def test_secrets_are_redacted(self):
        self.assertNotIn("abc123", redact_secrets("api_key=abc123"))


if __name__ == "__main__":
    unittest.main()
