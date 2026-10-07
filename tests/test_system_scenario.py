import unittest

from aibrain.scenario import run_complex_coding_scenario


class ComplexSystemScenarioTests(unittest.TestCase):
    def test_complex_coding_workflow_uses_the_full_brain(self):
        result = run_complex_coding_scenario()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["checks_passed"], 15)
        self.assertTrue(all(check["result"] == "PASS" for check in result["checks"]))


if __name__ == "__main__":
    unittest.main()
