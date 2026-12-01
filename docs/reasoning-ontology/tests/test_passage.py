"""Competency tests for document evidence: passages, publication dates, mentions and editions."""
import importlib.util
import unittest
from pathlib import Path

from rdflib import Literal, Namespace, RDF, RDFS

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("reasoning_validator", HERE / "validate.py")
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)
OT, IND = validator.OT, validator.IND
EX = Namespace("urn:opentrace:example:")


class PassageTests(unittest.TestCase):
    def setUp(self):
        self.graph = validator.load_graph(HERE / "examples/passage.ttl")

    def result(self):
        conforms, _, report, issues = validator.validate_graph(self.graph)
        return conforms, report + "\n" + "\n".join(issues)

    def conforms(self):
        conforms, report = self.result()
        self.assertTrue(conforms, report)

    def rejects(self, message):
        conforms, report = self.result()
        self.assertFalse(conforms, report)
        self.assertIn(message, report)

    def test_reference_passage_conforms(self):
        conforms, _, report, issues = validator.validate_graph(self.graph, meta_shacl=True)
        self.assertTrue(conforms, report + repr(issues))

    def test_publication_year_is_not_the_observation_period(self):
        # Published in 2023 about 2022: it gives no support for a 2023 claim.
        self.graph.set((EX.productionClaim, OT.period, EX.year2023))
        self.rejects("not through its publication date")

    def test_passage_without_observation_period_supports_no_period(self):
        self.graph.remove((EX.productionPassage, OT.observationPeriod, None))
        self.rejects("not through its publication date")

    def test_passage_without_period_can_support_an_undated_claim(self):
        self.graph.remove((EX.productionPassage, OT.observationPeriod, None))
        self.graph.remove((EX.productionClaim, OT.period, None))
        self.conforms()

    def test_observed_year_covers_a_season_within_it(self):
        self.graph.set((EX.productionClaim, OT.period, EX.longRains2022))
        self.conforms()

    def test_observed_season_does_not_cover_the_year(self):
        self.graph.set((EX.productionPassage, OT.observationPeriod, EX.longRains2022))
        self.rejects("not through its publication date")

    def test_mention_without_support(self):
        self.graph.set((EX.productionClaim, OT.about, IND.harvested_area))
        self.rejects("only mentions a concept")

    def test_edition_mismatch(self):
        self.graph.set((EX.productionClaim, OT.edition, Literal("2024")))
        self.rejects("from another edition")

    def test_passage_from_the_named_edition_supports_it(self):
        self.graph.set((EX.productionPassage, OT.document, EX.report2024))
        self.graph.set((EX.productionClaim, OT.edition, Literal("2024")))
        self.conforms()

    def test_claim_naming_no_edition_accepts_any(self):
        self.graph.remove((EX.productionClaim, OT.edition, None))
        self.graph.set((EX.productionPassage, OT.document, EX.report2024))
        self.conforms()

    def test_passage_needs_one_document(self):
        self.graph.remove((EX.productionPassage, OT.document, None))
        self.rejects("MinCountConstraintComponent")

    def test_document_needs_a_publication_date(self):
        self.graph.remove((EX.report2023, OT.issued, None))
        self.rejects("MinCountConstraintComponent")

    def test_document_kind_is_from_the_list(self):
        self.graph.set((EX.report2023, OT.documentKind, EX.blogPost))
        self.rejects("InConstraintComponent")

    def test_passage_is_evidence(self):
        self.assertIn((OT.Passage, RDFS.subClassOf, OT.Evidence), self.graph)
        self.graph.add((EX.otherPassage, RDF.type, OT.Passage))
        self.rejects("MinCountConstraintComponent")


if __name__ == "__main__":
    unittest.main()
