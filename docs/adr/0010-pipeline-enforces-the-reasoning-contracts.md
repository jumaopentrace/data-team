---
status: accepted
---

# The pipeline enforces the reasoning contracts

The RAG pipeline enforces the rules in `docs/reasoning-ontology/reasoning-contracts.yaml`. It checks the SQL, rows, passages and claims it already handles, inside the modules that handle them. `docs/reasoning-ontology/` remains the reference specification: concepts are modelled there and tested offline with SHACL before the pipeline enforces them. Answers never run RDF, SHACL or a triple store.

`docs/reasoning-ontology/pipeline-enforcement.yaml` names the module that performs each preflight step, operation and claim type, together with its known gap. A test fails when a contract has no mapping or a mapped module no longer exists. The pipeline keeps its existing requirement statuses. The map records which of them correspond to the contracts' valid, invalid, unknown and unsupported results, so no second status vocabulary is introduced. Rule outcomes reach users through the existing coverage notes, citations and confidence score; the API does not change.

The alternatives were to validate an RDF graph of each answer's evidence, or to add a reasoning layer between planning and generation. The first would mean converting every row and passage into triples on each request, with no check the existing SQL and citation validators cannot make directly. The second would add a second planner beside the one the system contract is consolidating. Coverage of documents, farming guidance and the pipeline steps is sequenced in `docs/plans/reasoning-ontology-coverage.md`.
