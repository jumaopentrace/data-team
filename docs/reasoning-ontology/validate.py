"""Offline SHACL validation and explicitly implemented semantic checks.

This is a reference validator, not an SQL planner or general inference engine.
Only YieldRule arithmetic is implemented. No network or ontology imports occur.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path

from pyshacl import validate
from rdflib import Graph, Namespace, RDF
from rdflib.namespace import PROV

HERE = Path(__file__).resolve().parent
OT = Namespace("urn:opentrace:reasoning:")
IND = Namespace("urn:opentrace:indicator:")
UNIT = Namespace("urn:opentrace:unit:")
QB = Namespace("http://purl.org/linked-data/cube#")


def load_graph(path: Path | str) -> Graph:
    graph = Graph()
    for source in (HERE / "ontology.ttl", HERE / "vocabulary.ttl", Path(path)):
        graph.parse(source, format="turtle")
    return graph


def _one(graph: Graph, subject, predicate):
    values = list(graph.objects(subject, predicate))
    if len(values) != 1:
        raise ValueError(f"{subject}: expected exactly one {predicate}")
    return values[0]


def _coordinate(graph: Graph, observation, *, exclude=()) -> frozenset:
    dimension_properties = set(graph.subjects(RDF.type, OT.DimensionProperty))
    return frozenset(
        (predicate, value)
        for predicate, value in graph.predicate_objects(observation)
        if predicate in dimension_properties and predicate not in exclude
    )


def _decimal(graph: Graph, subject, predicate=OT.numericValue) -> Decimal:
    value = Decimal(str(_one(graph, subject, predicate)))
    if not value.is_finite():
        raise ValueError(f"{subject}: non-finite numeric value")
    return value


def derive_yield(graph: Graph, activity) -> Decimal:
    """Compute t/ha from paired components; fail on unlicensed substitution.

    Result policy: six decimal places, decimal arithmetic, half-even rounding.
    Disjointness and completeness still need source/geometry evidence; graph
    membership alone does not prove those conditions.
    """
    if _one(graph, activity, OT.rule) != OT.YieldRule:
        raise ValueError(f"{activity}: unsupported computation rule")
    if str(_one(graph, activity, OT.ruleVersion)) != "1.0.0":
        raise ValueError(f"{activity}: unsupported YieldRule version")
    inputs = set(graph.objects(activity, PROV.used))
    if not inputs:
        raise ValueError(f"{activity}: no inputs")
    if len({str(_one(graph, row, QB.dataSet)) for row in inputs}) != 1:
        raise ValueError(f"{activity}: cross-source or cross-release ratio")
    common = {_coordinate(graph, row, exclude=(OT.indicator, OT.place)) for row in inputs}
    if len(common) != 1:
        raise ValueError(f"{activity}: input dimensions do not align")
    production, area = {}, {}
    for row in inputs:
        indicator = _one(graph, row, OT.indicator)
        coordinate = _coordinate(graph, row, exclude=(OT.indicator,))
        unit = _one(graph, row, OT.unit)
        value = _decimal(graph, row)
        if value < 0:
            raise ValueError(f"{row}: negative yield component")
        if indicator == IND.production_quantity and unit in (UNIT.t, UNIT.kg):
            target = production
            value = value if unit == UNIT.t else value / Decimal(1000)
        elif indicator == IND.harvested_area and unit == UNIT.ha:
            target = area
        else:
            raise ValueError(f"{row}: incompatible indicator or unit for YieldRule")
        if coordinate in target:
            raise ValueError(f"{activity}: duplicate component coordinate")
        target[coordinate] = value
    if not production or production.keys() != area.keys():
        raise ValueError(f"{activity}: missing corresponding production or harvested area")
    denominator = sum(area.values(), Decimal(0))
    if denominator <= 0:
        raise ValueError(f"{activity}: zero harvested-area denominator")
    with localcontext() as context:
        context.prec = 50
        return (sum(production.values(), Decimal(0)) / denominator).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_EVEN
        )


def membership_issues(graph: Graph) -> list[str]:
    """Detect cycles in a single scheme that exist during a common interval."""
    schemes = defaultdict(lambda: defaultdict(list))
    for record in graph.subjects(RDF.type, OT.PlaceMembership):
        member = _one(graph, record, OT.member)
        parent = _one(graph, record, OT.container)
        scheme = _one(graph, record, OT.membershipScheme)
        period = _one(graph, record, OT.validDuring)
        start = _one(graph, period, OT.start).toPython()
        end = _one(graph, period, OT.endExclusive).toPython()
        schemes[scheme][member].append((parent, start, end))
    issues = []
    for scheme, edges in schemes.items():
        for origin in edges:
            stack = [(origin, (), None, None)]
            while stack:
                node, path, low, high = stack.pop()
                for parent, start, end in edges.get(node, []):
                    left = max(low, start) if low is not None else start
                    right = min(high, end) if high is not None else end
                    if left >= right:
                        continue
                    if parent == origin:
                        issues.append(f"membership cycle in {scheme} during [{left}, {right}): {origin}")
                        stack.clear()
                        break
                    if parent not in path:
                        stack.append((parent, (*path, node), left, right))
            if issues and str(scheme) in issues[-1]:
                break
    return issues


def computation_issues(graph: Graph) -> list[str]:
    issues = []
    for activity in graph.subjects(RDF.type, OT.Computation):
        try:
            expected = derive_yield(graph, activity)
            output = _one(graph, activity, OT.output)
            if _one(graph, output, OT.recordKind) != OT.Derived:
                raise ValueError(f"{output}: computation output must be Derived")
            if _one(graph, output, OT.indicator) != IND["yield"]:
                raise ValueError(f"{output}: YieldRule output must have yield indicator")
            if _one(graph, output, PROV.wasGeneratedBy) != activity:
                raise ValueError(f"{output}: computation/output lineage mismatch")
            inputs = set(graph.objects(activity, PROV.used))
            if inputs != set(graph.objects(output, PROV.wasDerivedFrom)):
                raise ValueError(f"{output}: incomplete or extraneous input lineage")
            common = _coordinate(graph, next(iter(inputs)), exclude=(OT.indicator, OT.place))
            if _coordinate(graph, output, exclude=(OT.indicator, OT.place)) != common:
                raise ValueError(f"{output}: output dimensions do not align with inputs")
            actual = _decimal(graph, output)
            unit = _one(graph, output, OT.unit)
            if unit == UNIT.kg_per_ha:
                actual /= Decimal(1000)
            elif unit != UNIT.t_per_ha:
                raise ValueError(f"{output}: incompatible yield output unit")
            if actual != expected:
                raise ValueError(f"{output}: yield {actual} does not equal paired ratio of sums {expected}")
        except (ValueError, ArithmeticError) as error:
            issues.append(str(error))
    return issues


def validate_graph(graph: Graph, *, meta_shacl=False):
    conforms, report_graph, report = validate(
        data_graph=graph,
        shacl_graph=str(HERE / "shapes.ttl"),
        inference="rdfs",
        meta_shacl=meta_shacl,
        do_owl_imports=False,
        inplace=False,
    )
    issues = []
    if conforms:
        issues.extend(membership_issues(graph))
        issues.extend(computation_issues(graph))
    return bool(conforms and not issues), report_graph, str(report), issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, nargs="?", default=HERE / "examples/production.ttl")
    parser.add_argument("--report", type=Path, help="Optional SHACL report output in Turtle")
    parser.add_argument("--meta-shacl", action="store_true", help="Also validate the shapes graph")
    args = parser.parse_args()
    conforms, report_graph, report, issues = validate_graph(load_graph(args.data), meta_shacl=args.meta_shacl)
    print(report)
    for issue in issues:
        print(f"Semantic violation: {issue}")
    if args.report:
        report_graph.serialize(args.report, format="turtle")
    print(f"Reference profile conforms: {conforms}")
    raise SystemExit(0 if conforms else 1)


if __name__ == "__main__":
    main()
