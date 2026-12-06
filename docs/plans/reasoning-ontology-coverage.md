# Reasoning ontology coverage across the whole system

Status: in progress. D1, D2, A1, A2, A3, B1, B2, B3, C0, C1, C2, C4 and the domain coverage matrix were done on 30 November 2026, and A4 steps 1–6 by 4 December 2026; B4 and C3 wait for a go-ahead on the shared Qdrant cluster.

## Objective

Every answer the system gives must be licensed by an explicit rule. This covers numbers read from the Mart, statements taken from documents, farming guidance, and the steps the pipeline takes to get from a question to an answer.

`docs/reasoning-ontology/` states those rules for numeric observations only. This plan extends that coverage to the rest of the system. It also says where each rule is enforced in the running pipeline.

## Decision

- **The pipeline enforces the rules.** Checks run over the SQL, rows, passages and claims the pipeline already handles. The RDF/SHACL package remains the reference specification and the place where new concepts are modelled and tested offline. There is no triple store and no graph validation at answer time.
- **The API does not change.** Rule outcomes reach the user through the existing coverage notes, citations and ACF. They do not add new response fields.
- **One planner.** This plan adds rules to the existing modules. It does not add a reasoning layer beside them.
- **Division of work with [rag-system-contract.md](rag-system-contract.md).** That plan owns requirement scope, compilation, packing and deadlines. This plan owns meaning: which operations, comparisons and claims are licensed for a piece of evidence.

[ADR 0010](../adr/0010-pipeline-enforces-the-reasoning-contracts.md) records this decision.

## The 24 domains are the spine

The four layers below say *how* evidence is checked. The 24 thematic domains of the Continental OTA catalogue say *what* must be covered. [domain-coverage.yaml](../reasoning-ontology/domain-coverage.yaml) records, for every domain, the Mart classes, tables, registry measures and document corpora that serve it, the reasoning rules that apply to it, and its gaps. [test_domain_coverage.py](../reasoning-ontology/tests/test_domain_coverage.py) fails when a domain is missing or a referenced table, class, measure, corpus or rule does not exist.

Coverage on 30 November 2026, from the table profiles of 5 September:

| Status | Domains |
|---|---|
| served (3) | PROD, MKT, NUT |
| partial (15) | INP, CLIM, ECON, RES, TECH, MACC, POL, FSVC, LAND, GYI, HUM, LIV, FIN, DEM, WATR |
| documents only (6) | INV, FISH, PEST, EVT, CONF, ENRG |

How this works with the current database:

- Nothing in this matrix changes routing. A domain with no table is still answered from documents and the web, and the answer says the warehouse has no verified figures.
- Rules apply only where a table declares them, so an undeclared table behaves as before until its slice lands.
- Moving a domain from documents only to partial, or partial to served, needs a new source in the Mart and a registry measure. That is warehouse work. The matrix says which domains need it and which rules the new tables must declare.

Found while building the matrix, to fix in A4 (prices done, see A4 step 1): `agg_prices_country_month`, `agg_emissions_country_year`, `agg_economics_country_year` and `agg_forestry_country_year` store averages. The price rollup averages across markets without a stated basket, which the price rule forbids.

## The four layers

| Layer | What it covers | Ontology today | Pipeline today |
|---|---|---|---|
| A. Numeric observations | Mart facts, SQL, arithmetic | Specified, with a tested yield example | Partly enforced; aggregation rules missing |
| B. Document evidence | News, reports, policy, research, OTA passages | Not modelled | Passage admission and scoring exist; dates and scope are inconsistent |
| C. Procedural knowledge | How-to guidance, practices, doses, schedules | Not modelled | `formation` corpus retrieved by keyword; no guidance rules |
| D. Pipeline procedure | The eight preflight steps and their outcomes | Specified as obligations | Spread across modules; no traceable mapping |

### A. Numeric observations

The reference package already defines these rules: lookup, compare, aggregate, ratios, stocks, ordinal categories, units, missingness and derived yield.

Gaps measured on 29 November:

- Nothing stops generated SQL from averaging a ratio column, such as `AVG(yield_recomputed)` across crops or countries.
- Nothing rejects `COALESCE(measure, 0)`. `area_harvested` has about 181k nulls.
- The Africa shares in [africa_rank.py](../../ml-eng/ml/rag/chatbot/africa_rank.py) sum across sources. This is latent today, because the table has one source.
- `production_growth` in [price_list_answer.py](../../ml-eng/ml/rag/chatbot/price_list_answer.py) compares each country over its own first and last years.
- Only 2 of the 103 Mart schema YAMLs declare `column_units`. Additivity and ratio roles are declared nowhere.

Slices (A1–A4 are the slices from 29 November):

- **A1. Production aggregation contract.**
  - Declare additive and ratio roles next to `column_units` in the production YAMLs, `agg_production_country_year` and `fct_yield`.
  - Add a sqlglot check in `bq_sql_validate.py` that rejects aggregates over ratio columns and zero-filled measures. Its message names `SUM(num)/SUM(den)`, so the existing SQL retry can repair the query.
  - Pass: template, engine and bind SQL still pass, and the adversarial SQL is rejected.
  - Done on 30 November 2026. `validate_measure_aggregation` runs in the retriever's checks for every SQL source, in engine validation and in query-form admission. The bind compiler used to emit `AVG(yield_recomputed)` and `AVG(yield_value)` for ranked and itemized yields; it now emits `SAFE_DIVIDE(SUM(production_qty), SUM(area_harvested))` for any declared ratio. Tests: `ml-eng/ml/rag/tests/chatbot/test_measure_aggregation.py`.
- **A2. Shared period for growth.** Compare countries only over a shared first and last year; with no shared window, name no leader.
  - Done on 30 November 2026. `production_growth` compares countries over the widest first and last year they all report, and the sentence names that period. A product with no shared window is not compared.
- **A3. One source per series.** Aggregates over a table with a source column group by source or filter to one source.
  - Done on 30 November 2026. `validate_measure_aggregation` rejects a `SUM` of a declared additive measure unless it is grouped or partitioned by a source column (`source_key`, `source_id`, `organisation_name`) or the statement filters to one source. The Africa totals, shares and leaders are computed per source, and production growth is compared only within one source.
- **A4. Domain by domain.** Each served or partial domain declares the roles of its tables in their YAMLs, and the A1 checker enforces the rules listed for that domain in `domain-coverage.yaml`. Order:
  1. MKT: no average across markets without a stated basket and price basis, starting with `agg_prices_country_month`.
     - Done on 30 November 2026. The country-month rollup cannot meet the price rule: its dbt model (`data-eng/dbt/models/mart_dev/aggregates/agg_prices_country_month.sql`) averages `fct_prices.value` without grouping by unit or currency, and its `market_count` is `count(*)`. A read-only BigQuery check found 4,681 country-month groups that mix units and 5,686 that mix currencies, and row counts that differ from distinct markets in 208,955 groups (every FAOSTAT group, plus 7,908 others). The pipeline no longer routes to it: the PRC router, the national-rollup rule in `retrieval_contract.py`, the `market_price` measure, the PRC class card and schema card, the capability registry and the semantic relationships now name only `fct_prices`. Its YAML keeps the column description with a note on why it is not served, and the coverage ledger now marks it unsupported. National prices come from the `fct_prices` template, which groups by price type, source, unit and currency and counts distinct markets. Each averaged price row is now labelled "unweighted mean of N markets" in the evidence, and live answers state it ("averaged across 14 markets"). Tests: `ml-eng/ml/rag/tests/chatbot/test_national_prices.py`.
     - Still open: the dbt model fix (group by `unit_key` and `currency`, count distinct `market_key`) is a data-eng change and needs a dbt run. There is no weighted basket. A monthly question still gets period averages, not a monthly series.
  2. NUT and HUM: no averaging IPC phases, and no adding Phase 3+ to its own phases.
     - Done on 30 November 2026. A read-only BigQuery check showed that `fct_food_security` population rows hold only `population_3+`, so Phase 3+ cannot be added to its own phases in today's data. Scenarios are the live risk: Current Situation, Most Likely and Peak Needs sit side by side. Both rollups break the rules. `agg_food_security_country_month` sums population without grouping by scenario, which adds scenarios together in 1,454 of 1,892 country-months. `agg_food_security_monthly` joins on columns `fct_food_security` no longer has, so all 724 rows have null phase and scenario names and `total_population_affected` reaches 19.76 billion. Neither is routed any more (measure, FS class and schema card, national-rollup rules, FS engine preference, snapshot template, registry, relationships), and their YAMLs say why.
     - `fct_food_security.yml` declares `value` additive, `scenario_name` a series column, and `value` a quantity only under `measure_type = 'population'`. `validate_measure_aggregation` gains two generic rules from these keys: it rejects SUM or AVG of a measure without its quantity filter (phase codes are not added or averaged; MAX of a phase is allowed), and it rejects a sum across a series column that is not grouped, partitioned or filtered. The snapshot template now selects `scenario_name`, `measure_type`, `metric` and the date, and the evidence label names the scenario and says a classification value is a phase number, not a quantity. Tests: `ml-eng/ml/rag/tests/chatbot/test_ipc_aggregation.py` (12).
     - Found on the way: a year filter on any `time_key` table joins `dim_time`, which the table allowlist rejected for every table except the monthly IPC rollup. The allowlist now admits `dim_time` for tables with a `time_key` column (fertilizer, land use, pesticide, technology, research and others).
     - IPC questions about a year, a year range or "right now" now reach the warehouse. The registry has `latest` and `season` rows for `food_security_ipc` at country grain with `max_geo_level: national` (the old `sub_national` value ranked below a country question, so even the season row never matched). The snapshot template keeps the latest analysis per country and scenario in the asked period (`QUALIFY as_of_date = MAX(as_of_date) OVER (PARTITION BY country, scenario_name)`) and lists the current situation before projections; before, `ORDER BY value DESC LIMIT 1` returned the largest row across months and scenarios. "Phase 3 or worse/above/higher" all select `population_3+`. Scoped fact binds dropped IPC questions because they fix no scenario unless one is named: an unnamed scenario now defaults to Current Situation (Most Likely when the question asks for a projection), and a `measure_type` with a single metric of its own fixes that metric. Bind SQL now selects filtered discriminators too, so each row names its scenario and metric. Checked against BigQuery: Somalia 2024 gives 4,000,000 (Current Situation, analysis of 2024-11); "right now" gives 5,000,000 (2026-01). End to end, both questions answer from `fct_food_security` rows.
     - Still open: a year-range question gets the latest analysis in the range, not a series. Both dbt rollups need a data-eng fix.
  3. ECON, GYI and DEM: recompute shares from totals, and report changes in percentage points.
     - Done on 2 December 2026. A read-only BigQuery check showed these tables are long: one `value` column whose rows are headcounts, money totals, shares, per-worker money or mean hours, told apart only by `unit`. `fct_employment` holds `%` shares beside `1000 No` headcounts, and its `sex` column holds Total beside Female and Male. `fct_economics` holds `share_of_gdp` percentages beside money totals in current and constant prices.
     - Each table's YAML declares which rows add. `measure_conditions` now takes a list of values: `value` adds only in a count, area or money unit, filtered to one unit. `validate_measure_aggregation` therefore rejects SUM or AVG over share, rate and per-person rows, and tells the caller to report them as stored or recompute the share from its totals. `series_columns` keeps the Total from being added to its parts (`sex`; `measurement_form`; `industry` and `factor` in `fct_gender_inclusion`). The employment-share template already reports shares as stored and passes unchanged.
     - Both rollups are not served. `agg_economics_country_year` groups by item and measurement form but not element, so all 16,916 `share_of_gdp` groups average shares over different denominators. `agg_employment_country_year` averages male, female, both-sexes, urban and rural population into one number in 8,653 groups, because those rows have no indicator or sex. Country questions stay on `fct_employment` and `fct_economics`.
     - A change in a measure stored in percent is reported in percentage points on every warehouse row: `metric_direction` returns the difference in points and the trend line labels it. The verified-figures table and the price SQL already did this.
     - Still open: no regional employment share is served, because `fct_employment` stores no total-employment denominator for the agriculture share. The checker rejects averaging a share but does not verify that a recomputed share pairs the right numerator and denominator rows. `fct_population_dynamics` keys do not join `dim_geography`. Both rollups need a data-eng fix.
  4. LIV: livestock stocks are never summed across years; make livestock products discoverable alongside crops.
     - Done on 2 December 2026. A read-only BigQuery check showed FAOSTAT live animals are `fct_production` rows with `element = 'Stocks'` (unit `An`, `1000 An` for poultry, `No` for beehives), beside `Milk Animals` and `Laying` counts. Every row is repeated under `production_grain = 'gross_value'`. Live animals are CPC 021, milk 022, eggs 023, other animal products 029 and meat 211. FAOSTAT totals such as `Cattle and Buffaloes` carry `F` codes. Livestock questions used to bind only `fct_animal_health` (ILRI household rows) and found nothing.
     - A new measure, `livestock_population` (vocabulary `ind:livestock_population`), binds `fct_production` through the YAML: `measure_column_ids` names `value`, and `measure_row_filters` names `element = 'Stocks'` on the physical grain. Each species is its own row with its own unit, and each year is reported. The generic `livestock` measure no longer binds a country-year fact, because its tables are household or study grain. A word inside a longer phrase another measure names ("cattle" in "how many cattle", "population" in "cattle population") no longer requests a measure of its own.
     - `fct_production` declares `stock_measures`: `value` rows whose `element` is Stocks, Milk Animals or Laying. `validate_measure_aggregation` rejects a SUM of them that is not grouped by or filtered to one period. A mean over years and a sum of production flows still pass.
     - `product_group_prefixes` now returns every group named. "Livestock" and "animal products" resolve to CPC 02 and 211, so a request for crops and livestock products discovers both. A named group with no single product is answered by its members, never a summed total.
     - Data fix: `agg_production_country_year` added Kenya's 2,207,394 thousand eggs to its 110,370 t of eggs, because eggs also report Production in `1000 No`. The dbt model now sums tonnes only. It is not deployed.
     - Two retrieval bugs blocked every direct `fct_production` query. The retriever's column rewrite turned the value `geo_level = 'country'` into `'country_iso3'`; it now leaves string literals alone. The label check now accepts a column's single profiled value, which the binder already filters on. Live, Kenya's 2020 herd is 26,765,935 cattle, and a 2018–2020 "total" question returns each year and the change, not a sum.
     - Still open: there are no subnational herd counts. (Checked on 5 December 2026: the crops and livestock member list now returns all 119 Kenya 2020 members under `LIMIT 501`, and requirement rows bypass the context item limit, so the 50-row cap no longer applies.)
  5. CLIM and WATR: rainfall sums over time at fixed places, with spatial weights across places.
     - Done on 4 December 2026, as a guard only. A read-only BigQuery check found no rainfall or precipitation metric or column in any Mart table. `fct_climate` holds three things, told apart by `metric`: ERA5 `temperature_2m` in kelvin (unit column empty) on about 42,500 grid points across 40 countries, for 1 and 15 June 2023 only, stored again at `geo_level` city; NASA POWER noon irradiance for one date; and Climate Watch scenario figures for South Africa only. Before, all three probe questions (Kenya rainfall 2023, Kenya temperature June 2023, when the rainy season starts) ran no SQL and answered from documents; the rainfall requirement showed as `rejected`.
     - `fct_climate.yml` declares `intensive_columns: [value]`, `series_columns: [metric, geo_level]` and `place_columns` (latitude and longitude, for `point_obs` rows). `validate_measure_aggregation` gains three generic rules from these keys. A SUM of an intensive measure is rejected unless it is weighted (`SUM(value * w)`, the numerator of a weighted mean). An AVG is kept within one value of each series column. An AVG across places must be keyed by every place column, fixed to one place, or kept to rows that are not places; otherwise the message gives the area-weighted form `SUM(value * COS(latitude * ACOS(-1) / 180)) / SUM(COS(latitude * ACOS(-1) / 180))`. Read-only, that SQL gives Kenya 28.5 °C on 1 June 2023 against 28.5 °C unweighted; the weights matter away from the equator.
     - The capability registry now honours `unsupported_measure` and `unsupported_dimension` rows as well as `unsupported_grain`. `climate` is `unsupported_measure` at country (latest, year, year range, month, season), admin1 and admin2 grain, with the reason "No rainfall series in the mart". Live, the rainfall requirement is now `unsupported` and no warehouse query is attempted. Tests: `ml-eng/ml/rag/tests/chatbot/test_climate_aggregation.py` (14).
     - Still open: the rainfall rule (sum nonoverlapping intervals at a fixed place) waits for a rainfall source such as CHIRPS. Temperature is not served: two dates, no unit, and the Kenya mean of about 28 °C suggests a daytime reading, not a daily mean. The checker sees that weights are present, not that they suit the grid.
  6. INP, LAND, FSVC, FIN and the other partial domains, as their tables are confirmed.
     - Done on 4 December 2026. Read-only BigQuery checks covered every remaining fact table and rollup. Sixteen YAMLs now declare measure roles, and `validate_measure_aggregation` applies them with no new rule types:
       - Additive with a unit condition and stocks: `fct_land_inputs` (series `metric`, `input_grain`; areas and animal counts are stocks), `fct_emissions` and `agg_emissions_country_year` (series `metric`; kt, kg, t, TJ, ha and head only; head is a stock), `fct_food_balance` (series `element`; per-capita supplies do not add; opening stocks are stocks), `fct_investment` (shares and indices do not add).
       - Additive series: `agg_food_balance_country_year`, `fct_trade` (series `trade_grain` and `unit`, so FAOSTAT tonnes and FEWS NET bags stay apart), `fct_forestry`, `fct_machinery` (In Use is a stock), `fct_humanitarian`.
       - Intensive: `fct_air_quality`, `fct_vegetation` and `fct_soil_health` (area-weighted across grid points), `agg_soil_admin` (weighted by `point_count` across admin areas), `fct_household` scores and shares, and the rates and scores in `fct_animal_health`, whose counts and money are additive.
     - Four tables cannot meet the rules and are no longer served (measures, national-rollup rules, registry, classes, schema cards, semantic relationships). Each YAML says why. `agg_forestry_country_year` groups by item, grain and unit but not metric, so 154,281 of its 164,502 multi-row groups average different flows together, such as import value with export value. `fct_land_use` joins `dim_land_use` on none of its 1,157,786 rows, and its `area` column mixes seven FAOSTAT datasets. `fct_fertilizer` has 90 duplicate rows of 405 and no unit; `fct_pesticide` has 57 of 222. Fertilizer, pesticide and land use come from `fct_land_inputs`. `agg_emissions_country_year` and `agg_food_balance_country_year` were checked and kept: no group mixes metrics or units. Tests: `ml-eng/ml/rag/tests/chatbot/test_partial_domain_roles.py` (38).
     - Live, the trade, fertilizer and emissions probes ran the bind SQL with no rejection. Two older faults showed up, and both are fixed:
       - "How much fertilizer did Kenya use in 2020?" found nothing: the words "use in" bound the machinery element `In Use`, taken from the whole `dim_element`, to `fct_land_inputs`. Each fact table on a shared dimension now lists the item and element labels it holds (`bind_spine_labels`, profiled read-only on 4 December 2026), and an entity filter binds only a label the question names in full; a residual `n.e.c.` or `nes` label is never bound from a general word. Fertilizer and pesticide use are three measures, one per FAOSTAT dataset in `fct_land_inputs` (`metric = use_or_cover_agricultural_use`, `unit = t`, and that dataset's source; see the measure bases below): `fertilizer_use` (by nutrient), `fertilizer_product_use` (by product, chosen when a product such as urea is named) and `pesticide_use`. Nutrient totals and product tonnages count the same fertilizer two ways, so they are never mixed. Live on 5 December 2026, the fertilizer question returns the three nutrient rows and answers N 194,857 t, P2O5 167,235 t and K2O 19,635 t; the pesticide question returns the total of 6,228 t and its four classes.
       - "How much maize did Kenya import in 2021?" returned the rows, but the RARR reviser's 6,000-character evidence budget cut each of the 14 rows before its `Value:` line. Rows now state the value before the source description, grain and filters, and a reviser sentence that mentions "the draft" is removed. Live, the answer gives 483,000 t and 123.8 million USD.
       - "How much cropland does Kenya have?" with no year ran no query, for three reasons, all fixed on 5 December 2026. The capability registry had no country-year row for the land-input measures, so the turn was marked unsupported and the warehouse skipped; `land_inputs` and the three input-use measures now have rows. The unbounded query would scan 573 MB, over the 250 MB cap; `fct_land_inputs` (891 MB) and `fct_food_balance` (2.4 GB) joined the tables that need a time bound, so a question with no year reads the coverage window. The retriever scoped tables by the decomposer's first guess (`area_harvested`), not the measure the plan bound; the plan now passes its measures. Coverage is held per table and country, not per item (Kenya's forest rows reach 2025, cropland 2023), so a point lookup with no year reads the latest five years and leads with the newest row; a ranking keeps one year so years are never added. Live, the answer is about 7.47 million ha in 2023.
       - Done on 5 December 2026, the remaining code-only items:
         - FAOSTAT totals beside their parts. `Pesticides (total)` sits beside its classes, `Grand Total` beside every food-balance product, `All Animals` and `Agrifood systems` beside emissions sectors, and FAOSTAT item codes do not encode the hierarchy. The item column is now a declared series in `fct_land_inputs`, `fct_emissions`, `agg_emissions_country_year`, `fct_forestry`, `fct_economics`, `fct_investment`, `fct_trade`, `fct_food_balance`, `agg_food_balance_country_year` and `agg_production_country_year`, so a SUM across items is rejected unless grouped or filtered to one. The check accepts the dimension label (`item_name`, `product_name`) and the binder's `item_key IN (SELECT … WHERE item_name = …)`. `agg_production_country_year` declares a leaf filter: FAOSTAT aggregates carry CPC codes starting with F, so `cpcv2 LIKE '01%'` keeps primary crops only and the Africa total-crop ranking still passes. `fct_machinery` holds no totals and is unchanged.
         - Trade elements. FAOSTAT `element` holds flow and kind (Import quantity, Export value, Import Quantity Index); indices and ratios carry no unit and imports and exports share `t`. `element` is now a series in `fct_trade`.
         - Fertilizer imports and exports. `fertilizer_imports` and `fertilizer_exports` read the by-nutrient dataset's national `import_quantity` and `export_quantity` rows. They are chosen when a fertilizer word and an import or export word both occur anywhere in the question, and the use measures are not. Live, "How much fertilizer did Kenya import in 2020?" answers N 188,346 t, P2O5 171,288 t and K2O 32,351 t.
         - Emissions with no year. The time policy never reads past the current year, so "newest" and "recent" skip the 2030 and 2050 projections. `fct_emissions` has a registry row and a time bound. Country questions no longer swap it for `agg_emissions_country_year`: the rollup is unpartitioned, so every lookup scanned 448 MB, while the fact prunes by date (26 MB). The emissions measure reads FAOSTAT's Emissions_totals dataset in CO2 equivalent (AR5). Live, "What are Kenya's agricultural emissions?" returns 82 rows for 2022–2023 and answers 53.3 Mt CO2eq for IPCC Agriculture in 2023.
         - Tests: `test_entity_binding_and_row_trim.py` (26), new item-hierarchy cases in `test_measure_aggregation.py`, trade cases in `test_partial_domain_roles.py`. Fixtures that summed across items now filter one item.
       - Done on 5 December 2026, sources, catalogue and comparison:
         - Measure bases. A measure names what its rows measure (`basis`, such as `fertilizer_nutrient_use` or `agrifood_emissions_co2eq`), not a dataset hash. Each table lists, under `measure_bases`, every source whose rows measure that basis, with that source's column values, and the dimension members the basis holds (profiled read-only on 5 December 2026: 3 nutrients, 23 fertilizer products, 36 pesticide classes and 43 emissions items). A question reads every listed source, each returned as its own attributed series, so a new source such as AfricaFertilizer is one more entry under the basis. An entity filter binds only a member the basis holds: the decomposer had rewritten "How much fertilizer did Kenya use?" as "… use in agriculture?", which bound the land-use item Agriculture and emptied the nutrient rows.
         - Measure catalogue. The 33 measures moved from Python to `ml-eng/ml/rag/helpers/measure_catalogue.yaml`, with an `indicators` field keyed to the vocabulary's `ind:` IDs (9 measures map to 11 of the 12 IDs defined; `ind:methane_emissions` has no measure, since the emissions measure reads CO2 equivalent). The 214-indicator workbook is not in the repository, so those IDs are not yet mapped; the field takes them when the workbook arrives. Word rules that were code (`requires_words`, `excludes_words`) are catalogue fields.
         - Sources compared, never merged. When two or more sources report the same measure, product, place, period and unit, the evidence gains a comparison item that lists each source's value with its label, states the gap as a share of the larger value, and tells the generator to report each with its source and not to average them. One publisher repeating a value is not a comparison. No served cell has two sources today, so this has not been seen live.
         - Rewritten questions. The supervisor resolved measures from the decomposer's rewrite, so "… in agricultural production?" added production, whose 50 rows outranked the nine nutrient rows. When the user's own words name a measure, the rewrite can no longer add another; a translated question or a follow-up ("and in 2021?") names none itself and keeps the rewrite's measures.
         - Live on 5 December 2026: fertilizer use with no year returns nine nutrient rows for 2021–2023 (2023: N 166,621 t, P2O5 100,630 t, K2O 67,415 t) on repeated runs; imports, emissions, cropland and maize production are unchanged.
         - Tests: `test_sources_and_catalogue.py` (7), `test_supervisor_measure_routing.py` (2 new), and `test_entity_binding_and_row_trim.py` now checks basis predicates.
         - Three measures added as catalogue and table-YAML data, with no new code. `fertilizer_product_imports` and `fertilizer_product_exports` read FAOSTAT's by-product dataset (22 products); crop `trade` now excludes fertilizer words, because `fct_trade` holds no fertilizer. `methane_emissions` reads kilotonnes of CH4 from Emissions_totals (33 items) and maps `ind:methane_emissions`; CO2-equivalent `emissions` excludes methane words. Longer aliases ("livestock emissions", "livestock methane") keep "livestock" from adding a herd-count series. Live on 5 December 2026: Kenya imported 146,453 t of urea in 2020 and 209,463 t of DAP in 2023; agriculture emitted 1,295 kt of methane at the farm gate in 2023, and livestock 1,284 kt. Tests: 13 more in `test_sources_and_catalogue.py`.
       - Still open: the emissions answer called "All sectors without LULUCF" (94.7 Mt) "agrifood systems as a whole"; the rows are right but the generator mislabels a sibling total. "What are Kenya's methane emissions?", with no farming word, is judged out of scope by the decomposer, which reads its scope from the OTA catalogue; methane questions about agriculture or livestock are served. Nitrous oxide has no measure. A single-row urea answer is rendered as a table labelled "fertilizer products" rather than "Urea". FEWS NET border flows carry direction in `trade_flow`, which is not a declared series. The employment-share pairing check is not built, because `fct_employment` holds no total-employment denominator, so no share can be recomputed from it yet.
     - Still open: `fct_air_quality` sensors carry no place weights. `fct_insurance` has no numeric measure. The dbt fixes (forestry rollup by metric, fertilizer and pesticide dedupe, the land-use join) are not made.

  A domain's `gaps` entry is rewritten in the same change.

### B. Document evidence

What the ontology needs to add: a **passage** is evidence with a source identity, a document kind, a publication date, an observation period where stated, a place scope and an edition. A publication date is not an observation date. A passage that only mentions a term does not support a claim about it. [rag-system-contract.md](rag-system-contract.md) already requires the last point for requirement coverage.

What exists:

- `acf_metadata.derive_as_of_date` reads `as_of_date` and several year keys from the payload.
- `document_evidence.py` admits scoped passages and checks figure units for production, yield and employment share.
- `rarr.py` scores statements by `[Source N]` markers.

Gaps:

- OTA chunks carry no date or year, so ACF cannot score them. Fixing this needs a re-ingest that carries the report title and year from the Drive source.
- The number checks in `document_evidence.py` cover three measures. (B3 extends them to every measure that declares a unit.)
- RARR checks that a statement has a valid marker. It does not check that the claim type fits the evidence. For example, a causal sentence can cite an associated figure.

Slices:

- **B1. Passage evidence record (reference package).** Add the passage concepts and shapes to `ontology.ttl` and `shapes.ttl`, with competency tests that cover publication date versus observation period, mention without support, and edition mismatch. This slice is offline only.
  - Done on 30 November 2026, in the reference package only (no runtime change).
    - `ontology.ttl` adds Document (source, kind, publication date, edition), Passage (a kind of Evidence, with text, observation period and place scope) and the mention and statement links.
    - `shapes.ttl` checks the passage and document records and adds three claim rules. A passage supports a claim's period only when the period it observes covers it; its publication date does not count, and a passage with no stated period supports no period. A passage that only mentions a concept does not support a claim about it. A claim about a named edition is supported only by that edition.
    - `reasoning-contracts.yaml` states the three rules under `reported`; `pipeline-enforcement.yaml` records where the pipeline falls short.
    - Tests: `docs/reasoning-ontology/tests/test_passage.py` (14), on the synthetic `examples/passage.ttl`. The package's tests: 61 OK.
    - Finding: `document_evidence.py` admits a passage when its publication year falls in the asked window even if the years it states do not. Its fact candidates do require a stated year in the window, so figures are protected but explanations are not. Named editions are matched on the title's year only.
- **B2. Claim types in RARR.** Label each verified statement as reported, calculated, associated, causal or proposed, using the package's `claim_types`. A causal claim needs a passage that states a causal finding. Otherwise it is reported as associated or proposed. ACF and the API shape do not change; the label lives in the trace.
  - Done on 30 November 2026. `ml-eng/ml/rag/chatbot/claim_types.py` labels every RARR statement row with `claim_type`, and the Streamlit inspector shows it. Tests: `ml-eng/ml/rag/tests/chatbot/test_claim_types.py`.
    - A verified statement is reported, associated or causal. Causal wording ("because", "due to", "led to", "caused") stays causal only when a cited passage states a cause or names a causal design (randomised or field trial, impact evaluation, difference-in-differences). Otherwise it is labelled associated.
    - An unverified statement is proposed when it asserts a cause, an association, a hedge ("may", "could") or a recommendation, including one that opens with an instruction ("Apply ..."). Other unverified statements carry no claim type.
    - Nothing in RARR is labelled calculated: the reviser does no deterministic arithmetic, so its figures have no reproducible inputs or rule version. The deterministic answers (price list, Africa rank) are calculated by construction and are not labelled yet.
    - The labels are read from wording, so they are conservative: a passage that implies a cause without stating it ("rose as the drought cut the harvest") does not make a statement causal. Labels do not change ACF, the answer text or the API.
- **B3. Document numbers.** Extend the figure-unit check from the three current measures to every measure in `agri_measure_ontology.MEASURES` that declares a unit. Pass: a document figure supports a claim only with a matching product, place, period and unit.
  - Done on 30 November 2026. No measure declared a unit, so each measure with a single physical or money unit now declares `figure_units` in `agri_measure_ontology.py`, mirroring the permitted units in `vocabulary.ttl`: 17 measures, 14 units (mass, t/ha, kg/ha, ha, km², percent, mm, °C, USD, USD per worker, price per unit, people, head, t CO2e). Panels and composites (food balance, soil, HDI, socio-economic, research and news) declare none and get no figure candidates.
    - `document_evidence.py` replaces its three hard-coded patterns with one rule: a passage is a figure candidate for a requested measure only when one sentence names the measure, gives a figure in one of its units, states a year in the asked window, names the asked product when there is one, and names no country other than the asked ones. Before, only production was checked sentence by sentence; yield and employment share were checked across the whole passage, with no product or place check.
    - Tests: `ml-eng/ml/rag/tests/chatbot/test_document_figures.py` (19).
    - The candidate is a label on the evidence header ("Figure candidate for ..."); the answer model still decides what to cite, and RARR does not compare a cited figure's unit with the claim's.
- **B4. OTA dates (gated).** Re-ingest OTA with report title and year. This needs the Drive source to carry years, and a go-ahead for the shared Qdrant cluster.

### C. Procedural knowledge

This layer is the farming how-to service. Its answers come from the `formation` corpus (`doc_kind=agricultural_practise`, plus `textbook` for curricular questions), selected by `_FORMATION_RE` in `corpus_catalog.py`. No task mode or rule treats guidance differently from any other passage.

What the ontology needs to add:

- **Practice:** a named operation, such as planting, spacing, fertiliser application, pest or disease control, irrigation, harvest or storage, applied to a subject (a crop, a livestock species or a product form).
- **Applicability:** growth stage, agro-ecological zone, season, soil, rainfall and farming system, each with its source. Missing applicability is unknown, not universal. This follows the package's existing `applicability` operation.
- **Steps:** ordered steps, each with optional quantities that carry a unit and a basis, such as kg N per ha, seeds per hill or days after planting.
- **Source:** publisher, edition, date and review status. A recommendation is attributed to its source, not to OpenTrace.
- **Risk class:** guidance involving pesticides, veterinary medicines or other regulated inputs carries a label and registration caveat.
- **Claim type `guidance`:** a sourced recommendation. It is distinct from reported facts and from the system's own proposals.

Rules:

- Quote doses, rates and schedules only from a cited passage, with the same number and unit. The system never computes, converts or scales a dose without conversion evidence, which follows the existing unit rule.
- Do not merge steps from different sources into one procedure without saying so. Conflicting recommendations are presented separately.
- Do not transfer guidance written for one zone or season to another without stating the mismatch.
- A how-to answer with no supporting passage says so. It does not fill the gap with general model knowledge presented as sourced guidance.

Slices:

- **C0. Audit (read-only).** Read a sample of `formation` payloads and record which fields exist: crop, practice, zone, date, publisher, language. Trace three how-to questions through routing to see which task mode and corpora they get. Nothing is changed.
  - Done on 30 November 2026, against the shared Qdrant cluster and the live pipeline. Findings:
    - **The `formation` collection is empty (0 points).** No how-to question can retrieve practice guidance today. The other collections hold documents: news_data 33,786, research_other_papers 37,617, academic_papers 32,315, public_reports 3,568, policies 1,734, OTA_insights 566. The ingest code exists (`ml-eng/ml/rag/ingestion/formation_library.py`, from ML-064): it chunks the OpenTrace Agricultural Library PDFs with a catalogue CSV. When run, it stamps value-chain stage, commodity group, commodity, training topic, title, language, publisher, publication year and countries. It stamps no growth stage, agro-ecological zone, ordered steps or quantities. Why the collection is empty, and where the staged library lives, is not established.
    - **Routing.** Results for the three probe questions, from the live pipeline on 30 November:

      | Question | Task mode | Routed to | Collections searched | Statements verified | ACF |
      |---|---|---|---|---|---|
      | How do I grow mushrooms? | analytical | no class | all six (formation: 0 hits) | 0 of 33 | 0 |
      | How much fertilizer should I apply per hectare of maize in Kenya? | fact_lookup | `land_inputs` (INP, SOIL) | OTA, public reports, news | 2 of 16 | 9 |
      | How to control fall armyworm on maize in Nigeria | fact_lookup | `production` (PROD) | OTA, public reports, news | 1 of 34 | 2 |

    - The measure router claims practice questions: "fertilizer per hectare" becomes an inputs fact lookup, and "fall armyworm on maize" becomes a maize production lookup. The armyworm answer cites one Nigeria production figure from FAOSTAT and nothing about control. `_FORMATION_RE` matches "how to" and raises the formation boost to 0.17, but formation is not searched, because the class's corpus selection replaces the defaults.
    - The answers are written almost entirely from model knowledge (3 of 83 statements verified across the three). The fertilizer answer correctly declined to give a rate it could not verify.
  - Consequences:
    - C3 changes from tagging to **ingesting the library**: populate `formation` with `formation_library.py`, adding growth stage and zone where the catalogue supplies them. This is gated on locating the staged library and a go-ahead for the shared cluster.
    - A new slice, **C4. Guidance routing**, is needed. A practice question ("how do I", "how to", "how much … should I apply", "control", "treat", "plant") is a guidance job. It searches formation, academic papers and public reports, and runs no warehouse query unless the question also asks for a figure. This uses the existing job and corpus selection; it is not a separate planner.
    - Until formation is populated, C2 (dose grounding) is what stops an invented dose from being presented as verified.
- **C4. Guidance routing.** Done on 30 November 2026.
  - `is_practice_question` (`analytical_intent.py`) recognises "how do I/can we", "how to", "how much … should I", "what should I apply/plant/spray" and "best time/way/rate/dose". A question that also asks for statistics, data, a trend, or a separate "how much did …" clause is not a practice question.
  - `select_sources` (`routing_plan.py`) gives a practice question the reason `practice_guidance`: no warehouse leg, job `brief`, task mode `chat`, so the fact-lookup "lead with a number" format does not apply.
  - The corpus step (`graph.py`) searches `GUIDANCE_CORPORA` (formation, academic papers, public reports) for it. When a practice clause sits beside a figure clause, the indicator-context collections gain the guidance collections and the warehouse leg still runs.
  - Tests: `ml-eng/ml/rag/tests/chatbot/test_practice_guidance.py`.
  - Re-traced on the live pipeline:

    | Question | Task mode | Collections searched | Warehouse | Statements verified | ACF |
    |---|---|---|---|---|---|
    | How do I grow mushrooms? | chat | formation (0 hits), academic papers, public reports | not queried | 0 of 34 | 0 |
    | How much fertilizer should I apply per hectare of maize in Kenya? | chat | same | not queried | 2 of 14 | 5 |
    | How to control fall armyworm on maize in Nigeria | chat | same | not queried | 1 of 37 | 1 |

  - The armyworm answer now cites a pest-management paper instead of a production figure. Verification stays low because `formation` is empty and the academic matches are general. C3 (the library ingest) is what raises it.
- **C1. Practice concepts (reference package).** Add the classes, shapes and competency tests above. Test cases:
  - a dose without a unit
  - guidance from a different zone
  - two conflicting sources
  - a pesticide step without a caveat
  - Done on 30 November 2026, in the reference package only (no runtime change).
    - `ontology.ttl` adds Practice, PracticeKind (planting, spacing, fertiliser application, pest and disease control, irrigation, harvest, storage, animal health), PracticeStep, Quantity, GuidanceSource, AgroEcologicalZone and GrowthStage, with risk classes and the `guidance` claim type.
    - `shapes.ttl` checks that a practice has a kind, subject, source and steps with a unique order; that a dose has a value, a unit and a basis; that a guidance source has a publisher, year and review status; and that a regulated input carries a caveat. A guidance claim must cite a practice, must state a zone mismatch, and cannot merge two sources that recommend different doses for the same step. Missing applicability is allowed and stays unknown.
    - `reasoning-contracts.yaml` adds the `guidance` claim type and the zone-mismatch applicability rule; `pipeline-enforcement.yaml` maps guidance to the C4 and C2 modules and records what runtime does not check yet.
    - Tests: `docs/reasoning-ontology/tests/test_practice.py` (12), on the synthetic `examples/practice.ttl`. The package's tests: 47 OK.
    - Not covered: the formation ingest stamps no zone, stage or steps, so none of these shapes can be applied to real guidance until C3 and a richer ingest.
- **C2. Dose grounding in RARR.** A statement containing a quantity with a unit verifies only against a passage that has the same number and unit. Pass: an invented dose earns no verified marker.
  - Done on 30 November 2026.
    - `ml-eng/ml/rag/chatbot/dose_grounding.py` reads a dose as a number or range with a mass or volume unit per hectare, acre, plant or litre ("50 kg/ha", "100–150 kg of DAP per hectare", "5 ml per litre of water"). A statement's dose matches a passage when the unit is the same and the passage's number, rounded to the statement's decimals, is the same.
    - In `rarr.py`, after revision, a statement whose dose no cited passage states loses its `[Source N]` markers, so it counts as unverified. If no statement keeps a marker, the existing no-evidence note is added. The unmarked statements are recorded in `rarr.dose_unmarked`.
    - The check runs only on practice questions (`asks_for_practice`, from C4). Statistics answers are left to the existing check, because warehouse rows write units as column names (`kg_per_ha`) that the dose reader does not parse.
    - Formation passages had no citation line in `generator.py`, so the evidence block dropped them and they could never be cited. They now cite as `[Practice guide] title — publisher (year)`. This is a prerequisite for C3.
    - Tests: `ml-eng/ml/rag/tests/chatbot/test_dose_grounding.py`.
    - Live check, RARR mode: for Kenya maize fertilizer and Nigeria rice urea, the reviser had already removed every unsupported rate, so nothing was unmarked. The one verified statement ("1.3–1.7 t/ha") matched its cited passage. C2 is the backstop for a reviser that keeps an invented dose with a marker.
- **C3. Practice tagging at ingest (gated).** If C0 shows the payload lacks practice, crop or zone fields, tag `formation` chunks at ingest with ontology IDs. The `ADZA_ONTOLOGY_TAGGING` path already exists. This needs a re-ingest go-ahead.

### D. Pipeline procedure

The package's eight preflight steps, mapped to the modules that perform them today:

| # | Preflight step | Where it happens | Gap |
|---|---|---|---|
| 1 | Preserve the Question place and each time window | `turn_contract.py`, `time_resolver.py`, `time_policy.py`, `geo_policy.py`; ADRs 0002, 0003, 0007 | None known |
| 2 | Resolve reviewed, source-qualified mappings | `opentrace_ontology` via `ontology_routing.py` (flags off by default), `agri_measure_ontology.py`, `measure_vocab.py`, `product_vocab.py` | Mapping relation (exact, broader, related) is not carried; lexical matches can act as exact |
| 3 | Select a fact family and one representation | `class_table_router.py`, `capability_registry.py` | None known |
| 4 | Bind profile, measure, source, release and units | `bind_planning.py`, `compile_sql_from_bind.py`, `bq_table_schema_yaml.py` | Units and roles are missing in most YAMLs (A1, A4) |
| 5 | Validate observations before operations | `bq_sql_validate.py`, `sql_ast_validate.py`, `bq_context_enrich.py` | No aggregation or missingness checks (A1) |
| 6 | Check operation compatibility, coverage and denominators | `evidence_requirements.py`, `coverage_ledger.py`, `mart_coverage.py` | No shared period or one-source checks (A2, A3) |
| 7 | Deterministic arithmetic with inputs and rule version | `price_list_answer.py`, `africa_rank.py`, `numeric_grounding.py` | Rule versions are not recorded with results |
| 8 | Separate the claim types in the explanation | `rarr.py`, `acf_scoring.py`, `generation_prompt.py` | No claim-type labels (B2) |

Outcomes: the package returns valid, invalid, unknown or unsupported. The pipeline keeps the requirement statuses already used in `evidence_requirements.py`:

| Ontology outcome | Pipeline statuses |
|---|---|
| valid | satisfied |
| invalid | rejected |
| unknown | no_match, timed_out, unavailable, not_queried |
| unsupported | unsupported |

Slices (done on 30 November 2026):

- **D1.** [ADR 0010](../adr/0010-pipeline-enforces-the-reasoning-contracts.md) records the decision. [pipeline-enforcement.yaml](../reasoning-ontology/pipeline-enforcement.yaml) holds both tables above, plus the operations and claim types. The reference README now points its 214-indicator line at `ota_scope_catalogue.yaml`.
- **D2.** [test_enforcement.py](../reasoning-ontology/tests/test_enforcement.py) fails when a preflight step, operation, claim type or outcome is unmapped, when a mapped module no longer exists, or when a mapped status is not used by the pipeline. When a later slice closes a gap, it sets that entry's `gap` to null in the same change.

## Order

Each step is shippable and tested on its own, and keeps the product working end to end.

1. D1 and D2: the ADR and the traceability test. Docs and one test.
2. A1: production aggregation contract. This is the largest live risk to correct numbers.
3. A2 and A3: shared period and one source per series.
4. C0: formation audit (done). It found `formation` empty and practice questions misrouted.
4a. C4: guidance routing, so practice questions search the guidance corpora instead of becoming warehouse lookups (done).
5. C1 and B1: practice and passage concepts in the reference package (both done).
6. C2 and B2: dose grounding and claim types in RARR (both done).
7. B3 and A4: document numbers for every measure (done), then aggregation rules domain by domain.
8. B4 and C3: the OTA re-ingest and the first formation ingest, only with a go-ahead for the shared Qdrant cluster.

## Out of scope

- RDF, SHACL or a triple store at answer time
- any API or response-schema change
- causal inference
- the complete 214-indicator mapping
- a separate how-to planner; C4 uses the existing job and corpus selection

## Not verified

- C0 traced three questions. They show the failure modes; they do not measure how often practice questions are misrouted.
- The null and single-source figures in layer A come from the table profile of 5 September, not a live query.
