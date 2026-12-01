"""Every one of the 24 domains records what serves it and which rules apply (domain-coverage.yaml)."""
import re
import unittest
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
RAG = REPO / "ml-eng/ml/rag"
STATUSES = {"served", "partial", "documents_only"}


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def resolves(tree, dotted):
    node = tree
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


class DomainCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.domains = load(HERE / "domain-coverage.yaml")["domains"]
        cls.contracts = load(HERE / "reasoning-contracts.yaml")
        cls.classes = load(RAG / "helpers/mart_indicator_classes.yaml")["classes"]
        registry = load(RAG / "helpers/capability_registry.yaml")["entries"]
        cls.supported_measures = {str(e["measure"]) for e in registry if not e.get("status") and e.get("table")}
        catalog = (RAG / "chatbot/corpus_catalog.py").read_text(encoding="utf-8")
        cls.corpora = set(re.findall(r'^    "([a-z_]+)": CorpusSpec\(', catalog, re.M))

    def test_the_same_24_domains_as_the_vocabulary_and_the_ota_catalogue(self):
        vocabulary = set(re.findall(r"^dom:([A-Z]+) a ot:Domain", (HERE / "vocabulary.ttl").read_text(encoding="utf-8"), re.M))
        ota = {cat["code"] for cat in load(RAG / "helpers/ota_scope_catalogue.yaml")["categories"]}
        self.assertEqual(len(vocabulary), 24)
        self.assertEqual(set(self.domains), vocabulary)
        self.assertEqual(set(self.domains), ota)

    def test_every_reference_exists(self):
        for code, entry in self.domains.items():
            with self.subTest(domain=code):
                self.assertIn(entry["status"], STATUSES)
                self.assertTrue(str(entry.get("gaps") or "").strip(), "state the gaps")
                self.assertTrue(entry["corpora"], "name the document corpora")
                self.assertLessEqual(set(entry["corpora"]), self.corpora)
                self.assertLessEqual(set(entry["mart_classes"]), set(self.classes))
                self.assertLessEqual(set(entry["measures"]), self.supported_measures)
                for table in entry["tables"]:
                    self.assertTrue((RAG / "bq_mart_tables_yaml_files" / f"{table}.yml").is_file(), table)
                self.assertTrue(entry["rules"], "name the rules that apply")
                for rule in entry["rules"]:
                    self.assertTrue(resolves(self.contracts, rule), rule)

    def test_each_table_belongs_to_a_listed_mart_class(self):
        for code, entry in self.domains.items():
            facts = {t for cls in entry["mart_classes"] for t in self.classes[cls].get("primary_facts") or []}
            for table in entry["tables"]:
                with self.subTest(domain=code, table=table):
                    self.assertIn(table, facts)

    def test_status_matches_what_serves_the_domain(self):
        for code, entry in self.domains.items():
            with self.subTest(domain=code):
                if entry["status"] == "served":
                    self.assertTrue(entry["measures"] and entry["tables"])
                elif entry["status"] == "partial":
                    self.assertTrue(entry["tables"])
                else:
                    self.assertFalse(entry["tables"] or entry["measures"] or entry["mart_classes"])


if __name__ == "__main__":
    unittest.main()
