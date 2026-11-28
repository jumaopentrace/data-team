"""Competency questions and adversarial observations for the reference profile."""
import importlib.util
import unittest
from decimal import Decimal
from pathlib import Path

from rdflib import Graph, Literal, Namespace, RDF
from rdflib.namespace import PROV, XSD

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("reasoning_validator", HERE / "validate.py")
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)
OT, IND, UNIT, QB = validator.OT, validator.IND, validator.UNIT, validator.QB
EX = Namespace("urn:opentrace:example:")


class CompetencyTests(unittest.TestCase):
    def setUp(self):
        self.graph = validator.load_graph(HERE / "examples/production.ttl")

    def result(self):
        conforms, _, report, issues = validator.validate_graph(self.graph)
        return conforms, report + "\n" + "\n".join(issues)

    def rejects(self, message):
        conforms, report = self.result()
        self.assertFalse(conforms, report)
        self.assertIn(message, report)

    def test_reference_graph_and_shapes_conform(self):
        conforms, _, report, issues = validator.validate_graph(self.graph, meta_shacl=True)
        self.assertTrue(conforms, report + repr(issues))

    def test_aggregate_yield_is_ratio_of_sums(self):
        result = validator.derive_yield(self.graph, EX.yieldComputation)
        self.assertEqual(result, Decimal("1.000000"))
        self.assertNotEqual(result, (Decimal(1000) / 100 + Decimal(100) / 1000) / 2)

    def test_unit_conversion_preserves_quantity(self):
        self.graph.set((EX.productionA, OT.unit, UNIT.kg))
        self.graph.set((EX.productionA, OT.numericValue, Literal("1000000", datatype=XSD.decimal)))
        self.assertEqual(validator.derive_yield(self.graph, EX.yieldComputation), Decimal("1.000000"))
        self.assertTrue(self.result()[0])

    def test_missing_commodity_is_not_inferred(self):
        self.graph.remove((EX.productionA, OT.commodity, None))
        self.rejects("requires an explicit commodity")

    def test_duplicate_cell_is_not_averaged(self):
        for predicate, value in list(self.graph.predicate_objects(EX.productionA)):
            self.graph.add((EX.duplicate, predicate, value))
        self.rejects("Duplicate semantic coordinate")

    def test_wrong_unit_is_not_added_to_indicator(self):
        self.graph.set((EX.productionA, OT.unit, UNIT.ha))
        self.rejects("Unit must be explicitly permitted")
        self.assertNotIn((IND.production_quantity, OT.permittedUnit, UNIT.ha), self.graph)

    def test_unknown_dimension_is_not_discarded(self):
        self.graph.add((EX.productionA, OT.scenario, EX.projection))
        self.rejects("dimension must be declared")

    def test_valid_scenario_dimension_distinguishes_cells(self):
        self.graph.add((EX.profile, OT.optionalDimension, OT.scenario))
        for predicate, value in list(self.graph.predicate_objects(EX.productionA)):
            self.graph.add((EX.projectionA, predicate, value))
        self.graph.add((EX.projectionA, OT.scenario, EX.projection))
        self.assertTrue(self.result()[0])

    def test_different_trade_partner_dimension_distinguishes_cells(self):
        self.graph.add((EX.profile, OT.optionalDimension, OT.tradePartner))
        for predicate, value in list(self.graph.predicate_objects(EX.productionA)):
            self.graph.add((EX.otherPartner, predicate, value))
        self.graph.add((EX.otherPartner, OT.tradePartner, EX.areaB))
        self.assertTrue(self.result()[0])

    def test_projection_requires_model_lineage(self):
        self.graph.set((EX.productionA, OT.recordKind, OT.Modelled))
        self.rejects("Modelled observations require a scenario")

    def test_draft_indicator_is_not_served(self):
        self.graph.set((IND.production_quantity, OT.reviewStatus, OT.Draft))
        self.rejects("Reviewed")

    def test_interval_end_is_exclusive_and_after_start(self):
        self.graph.set((EX.year2023, OT.endExclusive, Literal("2023-01-01", datatype=XSD.date)))
        self.rejects("LessThanConstraintComponent")

    def test_nonfinite_numeric_is_rejected(self):
        self.graph.set((EX.productionA, OT.numericValue, Literal("NaN", datatype=XSD.double)))
        self.rejects("DatatypeConstraintComponent")

    def add_classification(self):
        self.graph.set((IND.ipc_phase, OT.reviewStatus, OT.Reviewed))
        self.graph.add((EX.classProfile, RDF.type, OT.ObservationProfile))
        for dimension in (OT.indicator, OT.place, OT.period, OT.method):
            self.graph.add((EX.classProfile, OT.requiredDimension, dimension))
        self.graph.add((EX.classSeries, RDF.type, OT.Series))
        self.graph.add((EX.classSeries, OT.profile, EX.classProfile))
        self.graph.add((EX.classSeries, OT.release, EX.release))
        self.graph.add((EX.classSeries, OT.indicator, IND.ipc_phase))
        self.graph.add((EX.phase, RDF.type, OT.CategoricalObservation))
        for predicate, value in (
            (OT.indicator, IND.ipc_phase), (OT.place, EX.areaA), (OT.period, EX.year2023),
            (OT.method, EX.syntheticClassification), (OT.series, EX.classSeries),
            (QB.dataSet, EX.release), (OT.sourceRecord, EX.rowA),
            (OT.recordKind, OT.Observed), (OT.categoryValue, OT.IPC3),
        ):
            self.graph.add((EX.phase, predicate, value))

    def test_ordinal_phase_is_a_category(self):
        self.add_classification()
        self.assertTrue(self.result()[0])

    def test_phase_code_does_not_become_a_numeric_quantity(self):
        self.add_classification()
        self.graph.add((EX.phase, OT.numericValue, Literal("3", datatype=XSD.decimal)))
        self.rejects("MaxCountConstraintComponent")

    def test_percentage_outside_declared_range_is_rejected(self):
        self.add_classification()
        self.graph.set((IND.agricultural_employment_share, OT.reviewStatus, OT.Reviewed))
        self.graph.set((EX.classSeries, OT.indicator, IND.agricultural_employment_share))
        self.graph.set((EX.phase, OT.indicator, IND.agricultural_employment_share))
        self.graph.remove((EX.phase, RDF.type, OT.CategoricalObservation))
        self.graph.add((EX.phase, RDF.type, OT.NumericObservation))
        self.graph.remove((EX.phase, OT.categoryValue, None))
        self.graph.add((EX.phase, OT.numericValue, Literal("150", datatype=XSD.decimal)))
        self.graph.add((EX.phase, OT.unit, UNIT.percent))
        self.rejects("outside the indicator's declared range")

    def test_derived_value_needs_full_lineage(self):
        self.graph.remove((EX.subsetYield, PROV.wasDerivedFrom, EX.areaHarvestedB))
        self.rejects("incomplete or extraneous input lineage")

    def test_incorrect_derived_value_is_rejected(self):
        self.graph.set((EX.subsetYield, OT.numericValue, Literal("5.05", datatype=XSD.decimal)))
        self.rejects("does not equal paired ratio of sums")

    def test_zero_denominator_is_rejected(self):
        for row in (EX.areaHarvestedA, EX.areaHarvestedB):
            self.graph.set((row, OT.numericValue, Literal("0", datatype=XSD.decimal)))
        self.rejects("zero harvested-area denominator")

    def test_missing_area_is_not_zero(self):
        self.graph.remove((EX.yieldComputation, PROV.used, EX.areaHarvestedB))
        self.rejects("missing corresponding production")

    def test_cross_source_ratio_is_rejected(self):
        self.graph.add((EX.otherSource, RDF.type, OT.Source))
        self.graph.add((EX.otherRelease, RDF.type, OT.DatasetRelease))
        self.graph.add((EX.otherRelease, OT.source, EX.otherSource))
        self.graph.add((EX.otherRelease, OT.releaseVersion, Literal("fixture-2")))
        self.graph.add((EX.otherRelease, PROV.generatedAtTime, Literal("2026-11-28T00:00:00Z", datatype=XSD.dateTime)))
        self.graph.set((EX.areaHarvestedA, QB.dataSet, EX.otherRelease))
        self.graph.set((EX.areaHarvestedA, OT.series, EX.otherAreaSeries))
        self.graph.add((EX.otherAreaSeries, RDF.type, OT.Series))
        self.graph.add((EX.otherAreaSeries, OT.release, EX.otherRelease))
        self.graph.add((EX.otherAreaSeries, OT.indicator, IND.harvested_area))
        self.graph.add((EX.otherAreaSeries, OT.profile, EX.profile))
        self.graph.set((EX.areaHarvestedA, OT.sourceRecord, EX.otherRow))
        self.graph.add((EX.otherRow, RDF.type, OT.SourceRecord))
        self.graph.add((EX.otherRow, OT.release, EX.otherRelease))
        self.graph.add((EX.otherRow, OT.recordKey, Literal("other-A")))
        self.graph.add((EX.otherRow, OT.relation, Literal("synthetic.other")))
        self.rejects("cross-source or cross-release ratio")

    def test_causal_claim_needs_more_than_a_graph_edge(self):
        self.graph.set((EX.yieldClaim, OT.claimType, OT.Causal))
        self.rejects("causal claim requires")

    def test_contextual_package_cannot_have_universal_factor(self):
        self.graph.set((UNIT.kg, OT.contextDependent, Literal(True)))
        self.rejects("Context-dependent units cannot declare")

    def test_geographical_cycle_is_checked_within_scheme(self):
        self.graph.add((EX.reverseMember, RDF.type, OT.PlaceMembership))
        self.graph.add((EX.reverseMember, OT.member, EX.KEN))
        self.graph.add((EX.reverseMember, OT.container, EX.areaA))
        self.graph.add((EX.reverseMember, OT.membershipScheme, EX.synthetic_admin))
        self.graph.add((EX.reverseMember, OT.validDuring, EX.year2023))
        self.graph.add((EX.reverseMember, PROV.wasDerivedFrom, EX.source))
        self.rejects("membership cycle")

    def test_different_geographical_schemes_do_not_form_cycle(self):
        for predicate, value in list(self.graph.predicate_objects(EX.memberA)):
            self.graph.add((EX.reverseMember, predicate, value))
        self.graph.set((EX.reverseMember, OT.member, EX.KEN))
        self.graph.set((EX.reverseMember, OT.container, EX.areaA))
        self.graph.set((EX.reverseMember, OT.membershipScheme, EX.otherScheme))
        self.assertTrue(self.result()[0])

    def test_nonoverlapping_historical_memberships_do_not_form_cycle(self):
        for predicate, value in list(self.graph.predicate_objects(EX.memberA)):
            self.graph.add((EX.reverseMember, predicate, value))
        self.graph.set((EX.reverseMember, OT.member, EX.KEN))
        self.graph.set((EX.reverseMember, OT.container, EX.areaA))
        self.graph.set((EX.reverseMember, OT.validDuring, EX.year2024))
        self.graph.add((EX.year2024, RDF.type, OT.Period))
        self.graph.add((EX.year2024, OT.start, Literal("2024-01-01", datatype=XSD.date)))
        self.graph.add((EX.year2024, OT.endExclusive, Literal("2025-01-01", datatype=XSD.date)))
        self.graph.add((EX.year2024, OT.calendar, EX.gregorian))
        self.assertTrue(self.result()[0])


if __name__ == "__main__":
    unittest.main()
