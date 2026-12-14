# PMF-derived carbon stock and fuel load

This stage populates the four schema-v8 intermediate results tables from the
existing item-quantity PMFs and resolved item properties. The outputs describe
a representative dwelling in each settlement and in the pooled survey. They
retain the SF approach of storing calculated inventory outputs for later
reporting and fire-model snapshots.

## Install the scripts

Copy the supplied files into the existing project, retaining these paths:

| File | Responsibility |
|---|---|
| `scripts/model.py` | Existing command-line dispatcher, extended with the new output choices |
| `scripts/inventory/build_dwelling_outputs.py` | Output registry, preview/apply orchestration, transactions and writes |
| `scripts/inventory/dwelling_outputs.py` | Shared input validation, PMF statistics, population metadata and aggregation helpers |
| `scripts/inventory/build_dwelling_carbon_stock.py` | Carbon detail and aggregate calculations |
| `scripts/inventory/build_dwelling_fuel_load.py` | Energy detail, aggregate and fuel-load-density calculations |

The scripts use the existing project dependencies and local-path configuration.
The schema-v8 initializer and statistical invalidation helper must already be
installed. If the database has been migrated to v8 and its item properties and
PMFs are current, no further initialization, re-ingestion or PMF rebuild is
needed for this step.

The accompanying schema reference documents the existing v8 fields; this update
does not add another schema version. The command reference remains a plain
Markdown cheat sheet for copying commands into a terminal.

## Run the calculations

Run commands from the Python project root with the usual virtual environment
active. Preview both output types without changing the database:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs
```

Populate both output families in one transaction:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs --apply
```

Check table counts and database integrity:

```powershell
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

For the current 46-item, nine-settlement input, the expected counts after a
successful combined build are:

| Table | Rows | Grouping |
|---|---:|---|
| `dwelling_item_carbon_stock` | 460 | 46 item types × 10 settlement/pooled groups |
| `dwelling_carbon_stock` | 40 | Four inventory scopes × 10 groups |
| `dwelling_item_fuel_load` | 460 | 46 item types × 10 settlement/pooled groups |
| `dwelling_fuel_load` | 40 | Four inventory scopes × 10 groups |

These counts describe the current input, rather than fixed limits built into
the scripts. Groups with no eligible observations still receive explicitly
labelled rows with NULL estimates. The pooled group uses
`settlement_code = NULL`, as in the PMF tables.

To rebuild one output family independently:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type carbon_stock --apply
python -m scripts.model --profile tom --db IS_inventory_db --type fuel_load --apply
```

Omit `--apply` to preview either command. A single-family run replaces only
that family's two tables and preserves the other output family. There is no
need to run the individual commands after a successful combined command.

## Calculation basis

The numerical input for each item is
`item_quantity_summary.quantity_mean`, which is the unconditional mean of its
stored PMF. Valid absence zeros remain in that mean. Each mean is multiplied
by the corresponding property from `item_carbon_stock`:

| Output | Property per item reference unit | Result units |
|---|---|---|
| Total carbon | `carbon_total_kg` | kgC per representative dwelling |
| Fossil carbon | `carbon_fossil_kg` | kgC per representative dwelling |
| Biogenic carbon | `carbon_biog_kg` | kgC per representative dwelling |
| Fuel load | `fire_load_MJ_per_reference_unit` | MJ per representative dwelling |

The reference units can be `item`, `m2`, `m`, `L` or `kg`. Geometry and material
mass have already been resolved into the quantities and per-unit properties;
they are not multiplied into the calculation again. Carbon and energy
completeness are assessed independently of full physical-mass completeness.

The expected category and whole-dwelling values sum the relevant item
expectations. The inventory scopes are `item_fixed`, `item_movable`,
`item_fuel` and `whole_dwelling`. Select the required scope when analysing the
results; adding a whole-dwelling row to its category rows would double count.

The pooled calculations use the existing pooled distributions, whose
frequencies combine the settlement observations. They do not average the
settlement means with equal weights.

### Item statistics and populations

Each item-detail row retains its actual `n_observations`, `n_present` and
`occurrence_probability`. It includes unconditional Q25, median and Q75, plus
separate mean and quartile fields ending in `if_present`.

Conditional statistics use the original item quantity greater than zero.
Filtering occurs before conversion to carbon or energy. A present item can
legitimately have zero fossil carbon, biogenic carbon or energy, so its
conditional output can be zero. If there are no occurrences, conditional
fields are NULL.

Quartiles use the existing inverse empirical CDF: the first observed support
value reaching `ceil(p × n)` cumulative observations, without interpolation.
The non-negative per-unit coefficient scales the quantity statistic.
Aggregate tables contain expected values only; no dwelling-total quartiles
are constructed by adding item quartiles.

Fixed, movable and stored-fuel populations remain independent. Aggregate rows
record `n_fixed`, `n_movable` and `n_fuel` separately. The shared loader reads
grouped category eligibility counts from `dwelling_resolved` for this metadata
only. It does not calculate carbon or energy for individual survey-response
dwellings. Item-specific exclusions can give an item a smaller denominator
than its category; the detail table preserves that difference.

### Missing data and genuine zeros

| Situation | Stored result |
|---|---|
| Observations exist and all relevant coefficients are known | Expected values with `result_status = complete` |
| Valid observations contain only absence zeros | Known zero contribution, including when the coefficient is unresolved |
| Positive quantities need an unresolved coefficient | Affected values remain NULL and the result is `incomplete` |
| No eligible observations | Expected/statistical values remain NULL and the result is `no_observations` |
| Total carbon is known but its origin split is incomplete | Total carbon can remain available while fossil/biogenic values remain NULL |

Missing contributions are not silently omitted from totals. A required
unknown contribution makes the affected aggregate component NULL. A missing
item-property row is a source-coverage error that must be resolved before a
build; a present row with NULL property fields can yield explicit incomplete
results.

`n_items_expected` and `n_items_resolved` count item-type contributions in an
aggregate. They are not physical item counts or survey sample sizes. A whole-
dwelling estimate requires usable contributions from all three categories;
one unobserved category is not treated as a zero category.

### Fuel-load density

For each settlement or pooled group:

```text
fuel_load_density_MJ_m2 = expected_fuel_load_MJ / representative_floor_area_m2
```

The denominator is the mean positive `area_floor_m2` from the matching
dwelling-geometry distribution. `n_floor_area` records its own sample size.
Category rows use the same group's dwelling floor area, so their densities
describe contributions per square metre of floor area.

The stored basis is `expected_load_over_mean_floor_area`. This is the modelled
density of the representative dwelling; it is not the mean of individual
dwelling energy/area ratios. A complete energy estimate can have unavailable
area and therefore NULL density. Known zero energy with positive area gives
zero density.

## Validation, rebuilds and provenance

Source validation checks schema/table availability, complete summary and item-
property coverage, category/reference-unit agreement, finite non-negative
numbers, PMF frequencies and probabilities, agreement between PMFs and stored
summaries, and consistency of the pooled frequencies. Invalid source snapshots
fail before any existing output is replaced.

Preview uses a read-only transaction. An applied run uses the existing
cooperative database lock and one `BEGIN IMMEDIATE` transaction. Both selected
families are prepared from the same snapshot; deletion and insertion occur in
that transaction. Failure rolls back the selected outputs together.

All rows produced by a combined run share a `build_id` and `created_at_utc`.
Each output family has its own deterministic SHA-256 `input_signature`, shared
by that family's detail and aggregate rows. It covers the relevant numerical
inputs, provenance such as source identifiers and notes, and the module's
`method_version`. Fuel signatures include the area inputs. Numerical property
values used only by another family are excluded. Rebuilding unchanged inputs
refreshes the run identifier and timestamp while retaining the input signature.

These fields describe the current results. They do not archive old results,
input workbooks or model code. The existing source catalogue continues to hold
workbook provenance.

Upstream ingestion, resolution and PMF rebuilding use the established
invalidation chain to clear dependent carbon and fuel-load results. After such
an update, rebuild the affected upstream stages, then run the intermediate
outputs again. Re-running this intermediate stage alone does not change the
input tables, PMFs or item properties.

### Verification on the supplied input snapshot

The implementation passed 21 intermediate-output tests and 27 existing PMF and
reporting regression tests (48 in total). The actual preview/apply/status
commands and existing item-report workbook export also completed successfully
on an isolated database copy. All 28 upstream tables and their contents were
preserved. The database integrity check returned `ok`, with zero foreign-key
violations, and all 1,000 calculated result rows were marked `complete`.

The pooled representative-dwelling estimates for that input snapshot were:

| Inventory scope | Carbon stock (kgC) | Fuel load (MJ) |
|---|---:|---:|
| Fixed items | 71.416747 | 3,122.790065 |
| Movable items | 60.373848 | 2,757.560975 |
| Stored fuels | 3.481085 | 180.571587 |
| Whole dwelling | 135.271681 | 6,060.922627 |

Whole-dwelling carbon comprised 27.147576 kgC fossil and 108.124105 kgC
biogenic carbon. The pooled mean positive floor area was 20.748037 m²
(`n_floor_area = 433`), giving a representative fuel-load density of
292.120293 MJ/m². Category sample sizes were 428 fixed, 493 movable and 414
stored-fuel observations. These are values for the supplied inputs, not fixed
defaults in the model. Stored calculations retain full numerical precision.

The optional development test file under `tests/` is not imported during normal
model operation and is not required to run the model. Its fixture setup is
documented in the test module. The five Python files under `scripts/` are the
runtime changes in this package.

## Adding another output type

Each calculation module prepares its own result-table rows from a validated
`OutputContext` and exposes an `OutputSpec`. The current carbon and fuel
modules each own a detail table and an aggregate table.

To add an output family:

1. Define its storage, units and interpretation, including any schema migration
   required for new tables. Add the dependent tables to
   `statistical_outputs.OUTPUT_TABLES` so upstream changes invalidate them.
2. Add a calculation module and its `OutputSpec`, declaring its name, tables,
   required property fields, preparation function, geometry requirement and
   method version.
3. Register that specification in `build_dwelling_outputs.py`. The main
   dispatcher derives the family-specific `--type` choices from the registry,
   so the existing carbon and fuel modules do not need to change.

Keep new scientific calculations in their output module. Extend the shared
context when a new family needs additional inputs, and advance
the module's `method_version` when its calculation conventions change.

## Next reporting stage

The current report command continues to export item quantities. The next
reporting update will read these stored carbon-stock and fuel-load results and
add their workbook sheets and figures. Fire-database snapshot integration and
emissions calculations follow separately.
