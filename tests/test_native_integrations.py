import json
import tempfile
import unittest
from pathlib import Path

from aibrain.native_integrations import NativeIntegrationCatalog


class NativeIntegrationCatalogTests(unittest.TestCase):
    def test_unverified_integrations_are_never_reported_as_active(self):
        with tempfile.TemporaryDirectory(prefix="native-integrations-") as directory:
            snapshot = NativeIntegrationCatalog(Path(directory)).snapshot()

        states = {provider["name"]: provider["status"] for provider in snapshot["providers"]}
        self.assertEqual(states["Cognee"], "not_configured")
        self.assertEqual(states["Graphiti"], "not_configured")
        self.assertEqual(states["Letta"], "not_configured")
        self.assertIsNone(snapshot["example"])

    def test_verified_native_cognee_snapshot_is_visible(self):
        with tempfile.TemporaryDirectory(prefix="native-integrations-") as directory:
            root = Path(directory)
            path = root / "integrations" / "cognee_laya.json"
            path.parent.mkdir(parents=True)
            path.write_text(
                json.dumps(
                    {
                        "provider": "Cognee",
                        "mode": "native",
                        "status": "active",
                        "version": "1.6.3",
                        "synced_at": "2026-10-08T00:00:00+00:00",
                        "source": {"title": "Example"},
                        "operation": {"api": "remember", "llm_key_used": False},
                        "graph": {
                            "nodes": [{"id": "case", "label": "Case Alpha", "type": "Entity"}],
                            "edges": [],
                        },
                    }
                ),
                encoding="utf-8",
            )
            snapshot = NativeIntegrationCatalog(root).snapshot()

        cognee = snapshot["providers"][0]
        self.assertEqual(cognee["status"], "active")
        self.assertEqual(cognee["mode"], "native")
        self.assertEqual(cognee["graph"]["nodes"][0]["label"], "Case Alpha")
        self.assertEqual(snapshot["providers"][1]["status"], "not_configured")

    def test_contract_like_payload_cannot_claim_native_status(self):
        with tempfile.TemporaryDirectory(prefix="native-integrations-") as directory:
            root = Path(directory)
            path = root / "integrations" / "cognee_laya.json"
            path.parent.mkdir(parents=True)
            path.write_text(
                json.dumps({"provider": "Cognee", "mode": "contract", "status": "active", "graph": {}}),
                encoding="utf-8",
            )
            snapshot = NativeIntegrationCatalog(root).snapshot()

        self.assertEqual(snapshot["providers"][0]["status"], "not_configured")


if __name__ == "__main__":
    unittest.main()
