"""Competency tests for procedural knowledge: practices, steps, doses and guidance claims."""
import importlib.util
import unittest
from pathlib import Path

from rdflib import Literal, Namespace, RDF
from rdflib.namespace import SKOS, XSD

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("reasoning_validator", HERE / "validate.py")
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)
OT, UNIT = validator.OT, validator.UNIT
EX = Namespace("urn:opentrace:example:")
MAIZE = Namespace("urn:opentrace:entity:OT:CROP:")["maize"]


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.graph = validator.load_graph(HERE / "examples/practice.ttl")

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

    def add_competing_guide(self, kilograms):
        """A second source's basal fertiliser practice for the same crop."""
        g = self.graph
        g.add((EX.otherGuide, RDF.type, OT.GuidanceSource))
        g.add((EX.otherGuide, SKOS.prefLabel, Literal("Synthetic soil guide", lang="en")))
        g.add((EX.otherGuide, OT.publisher, EX.researchInstitute))
        g.add((EX.otherGuide, OT.issued, Literal("2022", datatype=XSD.gYear)))
        g.add((EX.otherGuide, OT.reviewStatus, OT.Reviewed))
        for p, o in (
            (RDF.type, OT.Practice), (OT.practiceKind, OT.FertiliserApplication), (OT.subject, MAIZE),
            (OT.source, EX.otherGuide), (OT.riskClass, OT.Unregulated), (OT.step, EX.otherStep),
        ):
            g.add((EX.otherFertiliser, p, o))
        g.add((EX.otherStep, RDF.type, OT.PracticeStep))
        g.add((EX.otherStep, OT.stepOrder, Literal("1", datatype=XSD.positiveInteger)))
        g.add((EX.otherStep, OT.instruction, Literal("Band DAP beside the row at planting.")))
        g.add((EX.otherStep, OT.quantity, EX.otherDose))
        g.add((EX.otherDose, RDF.type, OT.Quantity))
        g.add((EX.otherDose, OT.numericValue, Literal(kilograms, datatype=XSD.decimal)))
        g.add((EX.otherDose, OT.unit, UNIT.kg))
        g.add((EX.otherDose, OT.basis, UNIT.ha))

    def test_reference_practices_conform(self):
        conforms, _, report, issues = validator.validate_graph(self.graph, meta_shacl=True)
        self.assertTrue(conforms, report + repr(issues))

    def test_dose_without_unit_is_rejected(self):
        self.graph.remove((EX.basalDose, OT.unit, None))
        self.rejects("A dose needs a unit.")

    def test_dose_without_basis_is_rejected(self):
        self.graph.remove((EX.basalDose, OT.basis, None))
        self.rejects("A dose needs a basis")

    def test_guidance_from_a_different_zone_must_say_so(self):
        self.graph.set((EX.basalClaim, OT.agroEcologicalZone, EX.drylands))
        self.rejects("must state the mismatch")
        self.graph.add((EX.basalClaim, OT.statesMismatch, Literal(True)))
        self.conforms()

    def test_missing_zone_is_unknown_not_universal(self):
        self.graph.remove((EX.basalFertiliser, OT.agroEcologicalZone, None))
        self.graph.set((EX.basalClaim, OT.agroEcologicalZone, EX.drylands))
        self.conforms()
        self.assertNotIn((EX.basalFertiliser, OT.agroEcologicalZone, EX.drylands), self.graph)

    def test_conflicting_sources_are_not_merged_into_one_claim(self):
        self.add_competing_guide("100")
        self.graph.add((EX.basalClaim, OT.supportedBy, EX.otherFertiliser))
        self.rejects("must be presented as separate claims")

    def test_conflicting_sources_as_separate_claims_conform(self):
        self.add_competing_guide("100")
        self.graph.add((EX.otherClaim, RDF.type, OT.Claim))
        self.graph.add((EX.otherClaim, OT.claimType, OT.Guidance))
        self.graph.add((EX.otherClaim, OT.supportedBy, EX.otherFertiliser))
        self.conforms()

    def test_agreeing_sources_can_support_one_claim(self):
        self.add_competing_guide("50")
        self.graph.add((EX.basalClaim, OT.supportedBy, EX.otherFertiliser))
        self.conforms()

    def test_pesticide_step_without_caveat_is_rejected(self):
        self.graph.remove((EX.armywormControl, OT.caveat, None))
        self.rejects("registration caveat")

    def test_guidance_claim_needs_a_practice(self):
        self.graph.set((EX.basalClaim, OT.supportedBy, EX.guideA))
        self.rejects("supported by a sourced practice")

    def test_step_order_is_unique(self):
        self.graph.set((EX.sprayStep, OT.stepOrder, Literal("1", datatype=XSD.positiveInteger)))
        self.rejects("Step order must be unique")

    def test_guidance_source_needs_a_publisher_and_year(self):
        self.graph.remove((EX.guideA, OT.publisher, None))
        self.rejects("MinCountConstraintComponent")


if __name__ == "__main__":
    unittest.main()
