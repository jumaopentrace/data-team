"""Inventory and export the existing repository catalogue without approving it.

The export is a navigation vocabulary. It does not infer numerical indicator
definitions, exact mappings, crop-country applicability, or geopolitical status.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import yaml
from rdflib import Literal, Namespace, RDF, URIRef
from rdflib.namespace import SKOS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SEEDS = ROOT / "ml-eng/opentrace_ontology/seeds"
ISO = ROOT / "ml-eng/opentrace_ontology/ontology_build/inputs/iso3166.csv"
CLASSES = ROOT / "ml-eng/ml/rag/helpers/mart_indicator_classes.yaml"
OT = Namespace("urn:opentrace:reasoning:")


def rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def entity(identifier):
    return URIRef("urn:opentrace:entity:" + quote(identifier, safe=":"))


def inventory():
    paths = [*sorted(SEEDS.glob("*.csv")), *sorted(SEEDS.glob("*.csv.gz")), ISO, CLASSES]
    sources = []
    for path in paths:
        entry = {
            "path": path.relative_to(ROOT).as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        if path.suffix in (".csv", ".gz"):
            entry["rows"] = sum(1 for _ in rows(path))
        sources.append(entry)
    types = Counter(row["entity_type"] for row in rows(SEEDS / "ontology_entities.csv"))
    classes = yaml.safe_load(CLASSES.read_text(encoding="utf-8"))["classes"]
    return {
        "version": "1.0.0",
        "basis": "Repository working-tree files identified by SHA-256; not a live warehouse audit",
        "counts": {
            "catalogue_entities": sum(types.values()),
            "entity_types": dict(sorted(types.items())),
            "repository_geography_rows": sum(1 for _ in rows(ISO)),
            "warehouse_indicator_classes": len(classes),
        },
        "indicator_classes": {code: spec["name"] for code, spec in classes.items()},
        "verification": {
            "proposed_domains": 24,
            "reference_indicator_definitions": 12,
            "reviewed_reference_definitions": 3,
            "original_214_indicator_workbook": "Not present as a verified source catalogue for this package",
            "original_287_value_systems": "Not reconciled; do not conflate catalogue entities with value chains",
            "source_records": "Preserved as supplied; export does not confer review approval",
            "geo_memberships": "No regional membership or sovereignty is inferred from ISO codes",
        },
        "sources": sources,
    }


def export_catalogue(path):
    """Stream N-Triples; preserve source relations as records, not new axioms."""
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        def triple(subject, predicate, value):
            nonlocal count
            stream.write(f"{subject.n3()} {predicate.n3()} {value.n3()} .\n")
            count += 1

        for row in rows(SEEDS / "ontology_entities.csv"):
            subject = entity(row["ontology_id"])
            triple(subject, RDF.type, OT.CatalogueConcept)
            triple(subject, SKOS.notation, Literal(row["ontology_id"]))
            triple(subject, SKOS.prefLabel, Literal(row["canonical_name_en"], lang="en"))
            triple(subject, OT.catalogueType, Literal(row["entity_type"]))
            triple(subject, OT.catalogueSource, Literal(row["primary_source"]))
            if row["scientific_name"]:
                triple(subject, OT.scientificName, Literal(row["scientific_name"]))

        # Reify source-supplied relationships. A source saying 'same_as' does
        # not silently become owl:sameAs or a reviewed exact analytical mapping.
        for index, row in enumerate(rows(SEEDS / "ontology_relations.csv")):
            subject = URIRef(f"urn:opentrace:catalogue-relation:{index}")
            triple(subject, RDF.type, OT.CatalogueRelation)
            triple(subject, RDF.subject, entity(row["subject_id"]))
            triple(subject, OT.cataloguePredicate, Literal(row["predicate"]))
            triple(subject, RDF.object, entity(row["object_id"]))
            triple(subject, OT.catalogueSource, Literal(row["source"]))

        for row in rows(ISO):
            subject = URIRef("urn:opentrace:place:iso3166:" + row["iso3"])
            triple(subject, RDF.type, OT.Place)
            triple(subject, SKOS.prefLabel, Literal(row["name"], lang="en"))
            triple(subject, OT.iso2, Literal(row["iso2"]))
            triple(subject, OT.iso3, Literal(row["iso3"]))
            triple(subject, OT.placeKind, OT.CountryOrTerritory)

        for code, spec in yaml.safe_load(CLASSES.read_text(encoding="utf-8"))["classes"].items():
            subject = URIRef("urn:opentrace:indicator-class:" + code)
            triple(subject, RDF.type, OT.IndicatorClass)
            triple(subject, SKOS.notation, Literal(code))
            triple(subject, SKOS.prefLabel, Literal(spec["name"], lang="en"))
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=HERE / "catalogue-manifest.json")
    parser.add_argument("--output", type=Path, help="Optional N-Triples export; aliases/codes/value mappings remain in the referenced seeds")
    args = parser.parse_args()
    manifest = inventory()
    if args.output:
        manifest["export"] = {"triples": export_catalogue(args.output), "format": "N-Triples"}
    args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest["counts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
