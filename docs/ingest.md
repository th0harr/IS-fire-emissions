# Ingestion System Architecture

This document describes the IS ingestion framework implemented by `scripts/ingest.py`.
The current registered ingest types are `vocab`, `rules` and `survey`. Ingestion stages
input values only; it does not resolve item properties or calculate carbon stocks.

## Path Resolution

The dispatcher resolves paths via `config/local_paths.yaml` using `--profile`,
`--db` and `--type`, as in the SF project. Both vocabulary and resolution inputs
use `config/vocab` relative to `IS_inventory_db`.

Add `rules` to `db_roots.IS_inventory_db.raw_types` and set
`paths.rules.rel_raw` to `config/vocab`. Keep the existing `vocab` and `survey`
entries; `survey` uses `raw/surveys`. Remove the old `resolution`
CLI path key. The `rules` CLI ingests both canonical resolution workbooks. Their internal
source types are `resolution` (item-property rules, retained for compatibility)
and `dwelling_resolution` (dwelling rules). Both use the existing `rules` path.

| Ingest type | Canonical input | Wrapper | Main logic |
|---|---|---|---|
| `vocab` | `IS_item_material_inputs.xlsx` | `scripts/inventory/ingest_vocab.py` | `scripts/inventory/vocab.py` |
| `rules` | `IS_inventory_resolution.xlsx` | `scripts/inventory/ingest_item_resolution.py` | `scripts/inventory/item_resolution.py` |
| `rules` | `IS_dwelling_resolutions.xlsx` | `scripts/inventory/ingest_item_resolution.py` | `scripts/inventory/dwelling_resolution.py` |
| `survey` | `dwelling_survey.xlsx` | `scripts/inventory/ingest_dwelling_survey.py` | `scripts/inventory/dwelling.py` |

`--scan` looks for the exact canonical filenames. For `rules`, both workbooks
are expected in the configured directory. Versioned archives are ignored.
`--file` accepts a single explicit path with one of the canonical filenames.

## Internal Ingest Module Interface

Each wrapper exposes the same five functions used in the SF ingestion system:

1. `scan_inputs(raw_dir)` — locate the canonical input workbook.
2. `plan(db_path, raw_dir, input_files)` — validate and preview an ingestion.
3. `prune_preview(db_path, raw_dir)` — returns an empty list for canonical workbooks.
4. `prune_apply(db_path, raw_dir)` — no separate prune operation is needed.
5. `ingest_apply(db_path, raw_dir, new_files)` — apply validated input in one transaction.

The dispatcher retains the original SF registry, configuration-driven database
selection and five-function contract. Both dry-run and applied commands call
`plan()`, and optional dictionary/list summaries are displayed. For an applied
command, the dispatcher acquires the existing cooperative lock before planning
and holds it through any prune and ingest operations. Dry-runs take no write
lock. Each ingester owns its transaction; combined prune and ingest are not a
single transaction across arbitrary modules.

Canonical-workbook preview uses a read-only SQLite connection and an in-memory
copy of the current database to execute the same validation and SQL as an
applied ingestion. Changed files are read and validated again before commit;
identical active sources need no new ingestion. Separate pruning is a no-op
for the current canonical workbooks, not a limitation of the dispatcher.

`ingest_utils.py` retains the SF timestamp, chunked SHA-256 hashing, source ID
lookup and schema-tolerant log entry helpers. Connections now require an existing
DB, with optional read-only mode. Canonical-workbook helpers are additive. The
old SF observation-table-specific deletion helper is not copied into IS; item
result invalidation belongs in the inventory layer. The expected schema version
is supplied by the ingester, rather than hard-coded in the shared utilities.

## Vocabulary ingestion

The workbook sheets `sources`, `materials`, `items` and `fixed_geometry` populate
`literature_sources`, `materials`, `item_dictionary`, `item_components` and
`fixed_geometry`. Evidence and read-me sheets are not ingested.

- Columns are matched by header name, not position.
- Material `composition_source` is stored under that name in schema v3 and later. A legacy
  `source` header is accepted; conflicting values in both columns are rejected.
- Excel formula caches are read using openpyxl. Uncached formulas and Excel errors
  are rejected. Recalculate and save the active workbook in Excel before ingesting.
- Blank values become SQL NULL; zero and explicit `unknown` remain distinct.
- Unresolved components and missing masses/densities/calorific values are not imputed.
- Fully specified component fractions must sum to one within a tolerance of 1e-6;
  explicit incomplete components remain available for resolution.
- Existing item and material keys are upserted. Child components and geometry rows
  are replaced. Obsolete definitions are removed only if this does not break existing
  survey, assumed inventory or resolution-rule references.

## Resolution-rule ingestion

### Item-property rules

The `item_resolution` worksheet is staged in the `item_resolution_rules` table after
vocabulary ingestion. Rules retain their source workbook hash and Excel row number.

Validation checks target and proxy references, one consistent split basis per target,
fractions summing to one, unique contributions, warning-code references and cycles
in item-proxy dependencies. Blank optional notes and warning codes are permitted.
`mass` and `calorific` are implemented calculation bases in the separate resolver. `volume` and `item` may be
staged but are reserved for future numerical resolution; the CLI flags them explicitly.
No proxy masses or equivalent fractions are calculated at ingestion.

### Dwelling rules

The canonical `IS_dwelling_resolutions.xlsx` workbook is placed in `config/vocab`,
alongside `IS_inventory_resolution.xlsx`. The existing `rules` wrapper dispatches
both files to their respective ingestion modules; no changes to `ingest.py` or
`local_paths.yaml` are required.

| Worksheet | Database destination |
|---|---|
| `geometry_parameters` | `geometry_parameters` |
| `geometry_resolution` | `dwelling_resolution_rules` + `dwelling_geometry_rules` |
| `inventory_resolution` | `dwelling_resolution_rules` + `dwelling_inventory_rules` |
| `fuel_resolution` | `dwelling_resolution_rules` + `dwelling_fuel_rules` |
| `energy_sources` | `energy_source_mapping` |
| `warning_definitions` | `warning_definitions` (merge by warning_code) |
| `literature_sources` | `literature_sources` (merge by citation_key) |

- Read controlled headers directly, retaining rule IDs, methods, descriptions,
  proxy references, citations, notes and exclusion flags. Ignore the developmental
  `review_status` column and the `read_me` worksheet.
- One parent row and one matching detail row are written for each rule. Retain
  the original worksheet row number and workbook hash in the parent table.
- Check unique keys, citation references, proxy/mapping item categories and
  database constraints. No numerical resolution or evaluation of survey fields
  occurs during ingestion.
- Merge the shared literature and warning catalogues; identical citation keys
  such as `MAY2026` occupy one row. Incoming definitions update matching keys,
  while unrelated definitions and historical warning rows are retained.
- Invalidate the current dwelling-resolved snapshot and all four statistical
  outputs before replacing geometry parameters, energy mappings and dwelling
  rules. Item-level stocks, item rules and survey observations are preserved.
- Each workbook has independent change detection, source provenance, validation
  preview and transaction. The scan plans both before applying new files; it
  is not one atomic transaction spanning both workbooks. The current workbooks
  do not depend on new definitions in the other workbook. If future item rules
  reference a new warning defined by the dwelling workbook, stage that workbook
  first using `--file`, then ingest the item rules.

For the current workbook, expect 19 parent rules (3 geometry, 7 inventory,
9 fuel), 8 geometry parameters, 7 mappings, 19 warning definitions and 6
literature entries (one shared with vocabulary). With the current item inputs
and resolved item stocks, the shared catalogues contain 23 literature entries
and 20 warning definitions. No resolved dwelling records are generated.

## Dwelling survey ingestion

The canonical `dwelling_survey.xlsx` workbook is located in `raw/surveys`.
The `dwelling` worksheet contains 44 fields, all staged together in
`dwelling_observations`, with database-generated `dwelling_id`, workbook
`source_id`, Excel `source_row` and nullable `warning_codes`. `settlements`
is populated from the distinct name/code pairs. Vocabulary must be present
first to satisfy item-name foreign keys.

- Read the controlled input headers directly; no spelling or case correction.
- Validate unique case IDs, consistent settlement name/code pairs, numeric
  types and non-negative quantities, and `yes`/`no`/blank boolean observations.
- Preserve all observed quantities and classifications, including explicit
  zeros, blank quantities (SQL NULL) and contradictory observations.
- Keep `tyres_on_roof` and `tyres_roof_count` independently. No proxy quantities
  or material assignments are made during ingestion.
- Ingest a changed survey as a complete replacement snapshot in one transaction.
  Preserve historical workbook sources, ingestion logs and warning records;
  old dwelling foreign keys in warnings become NULL, while case/source provenance
  remains. Internal dwelling IDs are snapshot-specific; use `case_id` for
  matching across versions. Unchanged active workbooks are skipped.
- Preserve item-level resolved stocks. Deleting the old survey snapshot
  cascades to resolved dwelling records, inventory contributions and rule
  assignments. Explicitly clear all four item/geometry PMF and summary tables
  before replacement, including pooled rows. Historical warning records remain.

## Source tracking and replacement

File content is hashed using SHA-256. An identical active source is a no-op. A
changed file triggers an atomic update, marking the old source inactive and adding
or reactivating the new source record. Successful applied changes are logged in
`ingest_log`; rejected operations are reported in the terminal and rolled back.
The log's `rows_inserted` counts new definitions and inserted replacement child
rows; updates and invalidated derived rows are described in the log message.
Previously ingested workbook contents must still be archived externally.

When either the vocabulary or item-resolution workbook changes, all four
statistical outputs, the resolved dwelling snapshot, `item_components_resolved`
and `item_carbon_stock` are cleared in dependency order within the same
transaction. Changing the survey or dwelling rules clears the statistical
outputs and dependent dwelling results while retaining item reference stocks.

The shared `scripts/inventory/statistical_outputs.py` helper clears
`item_quantity_pmf`, `item_quantity_summary`, `dwelling_geometry_pmf` and
`dwelling_geometry_summary`, including pooled rows. These tables do not have
dwelling foreign keys, so survey or dwelling deletion alone cannot invalidate
them by cascade. The helper does not commit; its caller owns the transaction.

Rebuild with `resolve_items`, `resolve_dwellings` and `inventory` after a
vocabulary/item-rule change, or with `resolve_dwellings` and `inventory` after
a survey/dwelling-rule change. An unchanged active workbook remains a no-op.
Preview runs invalidation only in their temporary validation copy. Failed
ingestion leaves the previous inputs, statistical/model-facing results and
active-source records intact for that workbook transaction. Historical source
and warning records remain available.

## CLI

Use schema v7 for ingestion and modelling. Run the initialiser only when
creating or upgrading a database; an existing v7 database needs no rebuild.
Vocabulary must be staged before resolution rules. The ingestion wrappers
import `SCHEMA_VERSION` from the initialiser. Existing staged inputs do not
need to be reingested solely because of the v5-to-v6 or v6-to-v7 migrations.
Original rule split fields remain in `item_resolution_rules`. The existing `rules --scan` command now
includes both resolution workbooks.

```powershell
python -m scripts.ingest --profile tom --db IS_inventory_db --type vocab --scan
python -m scripts.ingest --profile tom --db IS_inventory_db --type vocab --scan --apply
python -m scripts.ingest --profile tom --db IS_inventory_db --type rules --scan
python -m scripts.ingest --profile tom --db IS_inventory_db --type rules --scan --apply
python -m scripts.ingest --profile tom --db IS_inventory_db --type survey --scan
python -m scripts.ingest --profile tom --db IS_inventory_db --type survey --scan --apply
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

For the current workbooks, expect 23 shared literature sources (18 from
vocabulary plus five new dwelling references), 27 materials, 46 items,
66 components, eight fixed geometry definitions, seven item rule rows for
four items, 19 dwelling rules, 542 dwelling observations and nine settlements.

## Subsequent stages

The numerical item-property resolver, dwelling resolver (including partition
inference), and empirical item/geometry distribution builder are implemented
separately. See `model.md` for their methods and
[quick_run.md](../quick_run.md) for the ordered
preview/apply commands. The `inventory` model action follows dwelling resolution.
Dwelling carbon-stock aggregation, predictive event distributions and emissions
remain subsequent stages.

## Future SF back-port

When returning to SF, compare the tested IS dispatcher improvements against
the full SF module registry: display detailed plans, support dictionary-shaped
prune previews, retain dedicated lock errors, and plan under the cooperative
lock on applied runs. Consider adopting existing-database/read-only connection
modes and the canonical workbook helpers for suitable SF ingesters. Benchmark
in-memory previews before extending them to large FRIS databases. Canonical
source replacement, active source tracking and derived-output invalidation
require the relevant SF schema and dependency changes. Do not remove SF's
source-deletion helper until its SF consumers have been migrated.
