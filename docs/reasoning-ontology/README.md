# OpenTrace reasoning ontology, reference edition 1.0

This package defines the meaning of agricultural and food-system evidence and the conditions under which an intelligence system may use it. It combines a formal RDF/OWL vocabulary, executable SHACL constraints, explicit calculation contracts and a tested production/yield example. It is a reference package: the RAG runtime does not load it. The runtime enforces its contracts in its own modules, as decided in `docs/adr/0010-pipeline-enforces-the-reasoning-contracts.md`.

The model is open to new concepts. Its serving contract is strict: unfamiliar or invalid source records are preserved in Raw, but their presence does not license calculation, comparison or causal claims. Validation does not modify the vocabulary to make a record pass.

## Start here

- `ontology.ttl`: classes, typed relationships, stable identifiers and statistical dimensions.
- `vocabulary.ttl`: all 24 proposed thematic domains; 12 explicit indicator definitions, including three reviewed reference definitions and nine draft definitions; units and one versioned calculation rule.
- `shapes.ttl`: executable observation, indicator, profile, unit, release, provenance, claim, passage and practice constraints.
- `reasoning-contracts.yaml`: operation preconditions, aggregation policies, mapping rules, claim types and investigation patterns.
- `warehouse-binding.yaml`: a concrete, explicitly draft mapping to the existing physical-production Mart rollup.
- `examples/production.ttl`: entirely synthetic evidence with complete lineage and a correct combined yield.
- `examples/passage.ttl`: a synthetic report edition published in 2023 about the 2022 season, with one passage and the claim it supports.
- `examples/practice.ttl`: two synthetic extension guides, a fertiliser practice with a dose and a pesticide practice with its caveat.
- `validate.py`: offline SHACL validator, date/scheme-aware membership cycle checks and deterministic YieldRule checks.
- `tests/test_competency.py`: positive examples and adversarial competency questions.
- `tests/test_passage.py`: competency questions for passages: publication date versus observation period, mention without support and edition mismatch.
- `tests/test_practice.py`: competency questions for practices: a dose without a unit, guidance from another zone, conflicting sources and a pesticide without a caveat.
- `domain-coverage.yaml`: for each of the 24 domains, the Mart classes, tables, measures and corpora that serve it today, the rules that apply and its gaps. `tests/test_domain_coverage.py` checks every reference.
- `pipeline-enforcement.yaml`: the RAG module that enforces each preflight step, operation and claim type, with its known gap. `tests/test_enforcement.py` fails when a contract is unmapped or a mapped module no longer exists.
- `catalogue-manifest.json`: measured counts and SHA-256 references to existing repository vocabulary sources.
- `catalogue.py`: inventory regeneration and optional complete concept/relation export from existing seeds.

The downloadable bundle additionally contains `catalogue.nt` and copies of the manifest's original catalogue sources under `catalogue-sources/`. These remain source-supplied navigation data, not approved indicator definitions. The model and validator can be used independently; regenerating the repository inventory requires this checkout.

## What the package covers

The 24 themes from the discussion are represented: production, markets, inputs, climate, economics, resilience, technology, market access, nutrition, policy, value chains, land, inclusion, humanitarian emergencies, investment, livestock, fisheries, pests, events, conflict, finance, energy, demography and water. An indicator can belong to several themes.

Those themes are distinct from the repository's 15 Mart indicator classes. The separate namespaces prevent collisions. For example, the proposed domain `RES` means resilience and adaptation, while the existing Mart class `RES` means research system. Matching a code string cannot establish semantic equivalence.

The catalogue inventory contains **33,271 source-supplied entities**, **15 Mart classes**, and **251 rows in the repository geography input** at this package's creation. Those are repository counts, not a claim that there are 251 sovereign countries or that every entity has a verified measurement definition. Aliases, codes, relations and warehouse value mappings remain in the existing seed files referenced by the manifest.

The 214 indicator names now come from the Continental OTA Dashboard and are generated into `ml-eng/ml/rag/helpers/ota_scope_catalogue.yaml`. That catalogue gives names and categories only. Their definitions, units, applicability and relationships, and the workbook's 287 value systems, have not been reconciled against an authoritative source and are not invented here. The twelve definitions illustrate a precise format that can be applied to each verified workbook entry. A commodity is not automatically a complete value chain, and a vocabulary entity count is not a value-chain count.

## The domain model

```mermaid
flowchart LR
  D[Thematic domain] --> I[Indicator definition]
  C[Mart indicator class] --> I
  R[Dataset release] --> S[Series]
  P[Observation profile] --> S
  I --> S
  S --> O[Observation]
  SR[Source record] --> O
  O --> V[Value and unit or category]
  O --> X[Place, period and declared dimensions]
  O --> A[Computation with versioned rule]
  A --> Y[Derived observation]
  O --> CL[Attributed claim]
  Y --> CL
```

### Vocabulary concepts

A **domain** groups related subjects. An **indicator class** groups the facts the Mart already routes together. An **indicator** defines one measurable or classifiable quantity, its population, measurement basis, permitted units and aggregation policy. These are different identities.

A **taxon** identifies a biological group. A **commodity** identifies the subject of production, sale or use. A **product form** preserves distinctions such as shelled versus in-shell, fresh versus dried, and raw versus processed. A **value chain** relates a commodity to stages and transformations. Cottonseed can be a product of cotton; it is not a cotton cultivar merely because its name shares a prefix.

Existing source concepts can remain navigation concepts until reviewed. `catalogue.py` preserves their identifiers and source relations without turning every source relationship into a trusted OWL axiom. Existing multilingual aliases remain available in the catalogue; adding an English display label does not replace them or disambiguate them.

### Geography and time

The technical class `ot:Place` describes an observation's geographical support: a country or territory, administrative area, market or region. The product's **Question place** still has its existing meaning in the root glossary. Fine-grained observation supports do not relax that constraint.

Geographical membership records name the member, container, classification scheme, validity interval and source. AU regions, UN M49 groups, administrative boundaries, economic communities and ecological zones can coexist. They do not share one universal parent tree. The validator checks cycles within one scheme only while membership dates overlap.

The geography exporter preserves the repository ISO input as supplied. It does not manufacture regional memberships, infer sovereignty, or treat absence from a selected country scope as absence from Africa. Scope policy and geopolitical classification require their own sources.

Periods use `[start, endExclusive)` intervals and an explicit calendar. Publication dates, observation periods, source release times, reference instants and model execution times are distinct. A season can cross calendar years. Stock counts retain the instant to which they refer.

### Evidence and identity

A **source record** identifies an immutable row in a named source relation and release. One wide row can supply several observations: production, harvested area and yield have different indicator identities even when they came from the same row.

An **observation profile** declares all required and optional dimensions for a family. The semantic cell is the dataset release, series and complete declared coordinates. Markets, trade partners, scenarios, classifications, age groups, sexes, product forms and methods are coordinates when they change a value's meaning. A second value at the same coordinate is a conflict to investigate.

An absent dimension is not a default for "Total", "Both sexes", "Current Situation" or "National". A new source definition, revision or method must remain distinguishable. IDs remain stable when a concept is reviewed; approval does not require a new ID, an alias migration or rewriting history.

## Executable integrity rules

The serving profile checks that:

1. Each observation has one indicator, place, period, method, series, release and source record.
2. A numeric observation has exactly one finite decimal value and a reviewed, compatible unit. A categorical observation has one value from the indicator's declared code list.
3. An observation uses a reviewed indicator definition. Draft definitions remain discoverable without becoming approved analytical inputs.
4. The series, observation and source record agree on release and indicator.
5. Required dimensions are present, dimensions are single-valued IRIs, and known dimensions are declared by the profile.
6. Commodity-specific indicators have an explicit commodity. Neither a country nor an emissions label supplies a missing species.
7. Periods are ordered and duplicate semantic coordinates fail validation.
8. Derived observations retain a versioned rule, computation activity and contributing inputs. The reference validator also checks YieldRule arithmetic and complete input lineage.
9. Modelled values name a scenario and model run. Stock values name their reference instant.
10. Context-dependent units cannot advertise an unconditional conversion factor.
11. Reviewed resolved mappings identify a target, source scope, rationale and reviewer.
12. Causal claims identify evidence and a causal method. Passing that metadata check does not establish that the method or claim is scientifically sound.
13. A practice names its kind, subject, source and ordered steps. Its source names a publisher, year and review status. A dose in a step has a value, a unit and a basis, such as per hectare or per plant.
14. A missing zone, growth stage or season on a practice is unknown, not universal. A guidance claim about a different agro-ecological zone states the mismatch.
15. A guidance claim is supported by a practice. Practices from different sources that recommend different doses for the same step are separate claims, not one merged procedure.
16. Practices involving a regulated pesticide, veterinary medicine or other regulated input carry a label and registration caveat.
17. A passage belongs to one document, which names its source, kind and publication date. A claim about a period is supported by a passage only when the period the passage observes covers it. The publication date does not count.
18. A passage that only mentions a concept does not support a claim about it. A claim about a named edition is supported only by a passage from that edition.

SHACL deliberately remains separate from OWL entailment. A missing assertion can be unknown under open-world semantics and still fail the application's required-fields contract.

## Calculation and reasoning rules

The complete operation contracts are in `reasoning-contracts.yaml`. Their central rules are:

- **Lookup:** select conforming evidence for the actual Question place and each requested window; preserve source attribution.
- **Comparison:** align quantity definition, product form, population, units, method and statistical basis. Separate sources remain separate series.
- **Aggregation:** establish disjoint support and declared additivity. Do not add a subtotal to its components or combine detailed rows with the same rows' rollup. Label incomplete coverage as a named subset.
- **Ratios:** reconstruct from aligned numerators and denominators. Different rates have different denominators; population is not a universal weight.
- **Stocks:** do not sum reference instants across time.
- **Ordinal categories:** phase identifiers are categories, not distances or quantities to average.
- **Units:** convert only with sufficient evidence. Currency date, real/nominal basis, purchasing-power basis, package size, commodity form and local measures can make a conversion contextual.
- **Missingness:** missing or suppressed values do not become zero. A zero denominator produces an unsupported calculation, not zero yield.
- **Hypotheses:** a drought or policy event suggests questions to investigate. It does not assert an observed production response, price direction or a universal time lag.

The reference YieldRule computes:

```text
combined_yield = sum(production_t) / sum(corresponding_harvested_area_ha)
```

It requires matching source release, commodity, form, method, period and paired spatial support. The implementation performs decimal arithmetic and rounds the final t/ha result to six decimal places with half-even rounding. The graph validator checks that the stored output agrees with that result.

In the synthetic example, area A produces 1,000 t from 100 ha and area B produces 100 t from 1,000 ha. Their combined yield is **1 t/ha**. A simple average of the local yields would be **5.05 t/ha**, which is wrong for the combined area. The example names the two-area subset; it does not claim that the areas cover all Kenya.

## Mapping the existing Mart

Facts remain in the Mart. Raw preserves source input. An ontology-backed view or query adapter can emit observations without duplicating all data into a triple store.

`warehouse-binding.yaml` follows the existing `agg_production_country_year` model's country/product/year/source grain and its three measure columns. It stays draft because upstream form, complete source lineage, support and actual normalized values have not been audited. Its mapping does not activate a new runtime path.

Source-qualified mapping assertions distinguish exact, close, broader, narrower, related and unresolved matches. An approved exact mapping may establish a canonical identity within its declared source scope. Broader, related and lexical matches can help discovery, but cannot substitute one quantity for another.

A land-use class, species, sex or emissions inventory category is normally a dimension or vocabulary concept. A new dimension value does not automatically require a new indicator. An organization can be a provenance agent; a sensor can be relevant to method and provenance. Neither needs to be discarded as "infrastructure" merely because it is not a measurement.

## Run the checks

Use Python 3.12 or later in an environment with the package-specific dependencies. The main application requirements are unchanged.

```powershell
python -m pip install -r docs/reasoning-ontology/requirements.txt
python docs/reasoning-ontology/validate.py --meta-shacl
python -m unittest discover -s docs/reasoning-ontology/tests -v
```

Validate another Turtle observation graph:

```powershell
python docs/reasoning-ontology/validate.py path/to/observations.ttl --report path/to/report.ttl
```

Generate an inventory or export all existing catalogue entities, source relation records, repository ISO places and Mart classes:

```powershell
python docs/reasoning-ontology/catalogue.py
python docs/reasoning-ontology/catalogue.py --output catalogue.nt --manifest exported-catalogue-manifest.json
```

The exporter runs from this repository checkout because it references the existing seeds. Labels, codes and warehouse mappings remain governed by that catalogue. Source relations are reified records and do not silently become exact matches. No runtime operation downloads external ontologies or evaluates an arbitrary formula string.

## Assurance boundary

The checked model, shapes and reference computation form an end-to-end working example. This is not a deployed SQL binder, complete 214-indicator mapping, universal conversion service, geometrical coverage checker or causal inference engine. Those capabilities need actual source contracts and execution checks.

SHACL certifies conformance to this application profile. It does not certify source truth, reviewed causal validity or full compliance with every RDF Data Cube integrity constraint. Matching input coordinates alone does not prove that geographical areas or statistical categories are disjoint. The executor must obtain that evidence before reporting a complete aggregate.

## Standards and local sources

- [RDF Data Cube](https://www.w3.org/TR/vocab-data-cube/) provides the dimension/measure/attribute and observation-profile foundation.
- [SKOS](https://www.w3.org/TR/skos-reference/) provides concepts, multilingual labels and distinct mapping relationships.
- [PROV-O](https://www.w3.org/TR/prov-o/) provides entities, activities, agents and derivation lineage.
- [SHACL](https://www.w3.org/TR/shacl/) provides the executable graph constraints.
- [OWL 2 primer](https://www.w3.org/TR/owl2-primer/) explains open-world entailment and its distinction from database constraints.
- Root `CONTEXT.md` and `docs/adr/0001-answers-read-the-mart.md` establish the existing Place, Source and Mart contracts.
- Existing ontology seeds, Mart indicator classes and physical-production SQL are identified in `catalogue-manifest.json` and `warehouse-binding.yaml`.
