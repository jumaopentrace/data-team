"""Every reasoning contract names the pipeline module that enforces it (ADR 0010)."""
import unittest
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]


def load(name):
    return yaml.safe_load((HERE / name).read_text(encoding="utf-8"))


class EnforcementMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load("reasoning-contracts.yaml")
        cls.enforcement = load("pipeline-enforcement.yaml")

    def assert_entry(self, label, entry):
        self.assertTrue(entry.get("modules"), f"{label} names no module")
        self.assertIn("gap", entry, f"{label} must state its gap, or null")
        gap = entry["gap"]
        self.assertTrue(gap is None or (isinstance(gap, str) and gap.strip()), f"{label} has an empty gap")
        for module in entry["modules"]:
            self.assertTrue((REPO / module).is_file(), f"{label}: {module} does not exist")

    def test_every_preflight_step_is_mapped_in_order(self):
        steps = [entry["step"] for entry in self.enforcement["preflight"]]
        self.assertEqual(steps, self.contracts["preflight"])
        for entry in self.enforcement["preflight"]:
            self.assert_entry(entry["step"], entry)

    def test_every_operation_is_mapped(self):
        self.assertEqual(set(self.enforcement["operations"]), set(self.contracts["operations"]))
        for name, entry in self.enforcement["operations"].items():
            self.assert_entry(name, entry)

    def test_every_claim_type_is_mapped(self):
        self.assertEqual(set(self.enforcement["claim_types"]), set(self.contracts["claim_types"]))
        for name, entry in self.enforcement["claim_types"].items():
            self.assert_entry(name, entry)

    def test_outcomes_map_onto_statuses_the_pipeline_uses(self):
        outcomes = dict(self.enforcement["outcomes"])
        source = (REPO / outcomes.pop("module")).read_text(encoding="utf-8")
        self.assertEqual(set(outcomes), set(self.contracts["failure_results"]))
        statuses = [status for group in outcomes.values() for status in group]
        self.assertEqual(len(statuses), len(set(statuses)), "a pipeline status maps to two outcomes")
        for status in statuses:
            self.assertIn(f'"{status}"', source, f"the pipeline never uses status {status!r}")

    def test_yield_mapping_points_at_the_ratio_of_sums(self):
        model = (REPO / self.enforcement["operations"]["derive_yield"]["modules"][0]).read_text(encoding="utf-8")
        self.assertRegex(
            model,
            r"safe_divide\(\s*sum\([\w.]*production_qty\)\s*,\s*sum\([\w.]*area_harvested\)\s*\)\s+as\s+yield_recomputed",
        )


if __name__ == "__main__":
    unittest.main()
