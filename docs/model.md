# Modelling System Architecture

This document describes the internal modelling framework used by
`scripts/model.py`, adapted from the SF project. Each model type is implemented
as a separate module and registered in the `MODELLERS` dictionary.
Reporting remains separate from model building.

| Model type | Derived outputs |
|---|---|
| `resolve_items` | Item properties and carbon stock per reference unit |
| `resolve_dwellings` | Dwelling geometry, inventory quantities and category eligibility |
| `inventory` | Item quantity and dwelling geometry PMFs and summaries |
| `dwelling_outputs` | Both carbon-stock and fuel-load intermediate output families |
| `carbon_stock` | Stored PMF-derived item and representative-dwelling carbon stocks |
| `fuel_load` | Stored PMF-derived fuel loads and representative fuel-load density |
| `fire_emissions` | Generated CO2 scenario snapshot, derived from stored dwelling carbon stocks |

---

## Path Resolution

`scripts/model.py` resolves the database path from `config/local_paths.yaml`:

- `--profile` selects the local SharePoint root.
- `--db` selects the database handle from `db_roots`.
- `--type` selects the modelling action from `MODELLERS`.
- `--apply` saves the model results; without it, the command previews the build.
  Inventory models write their derived SQL tables. `fire_emissions` saves a
  generated JSON snapshot and registers its code-defined literature references
  in the existing catalogue. Inventory inputs and calculated stocks are preserved.
- `--dwellings` is available only for `fire_emissions` and supplies an optional
  positive hypothetical-event dwelling count; its default is one.

No raw-data path is resolved by the model dispatcher. Modelling uses staged
SQLite inputs. There are no SF-specific modelling registrations or `--assumed`
arguments in the current IS wrapper.

## Internal Model Module Interface

The common module interface is `builder(db_path, *, apply=False)`.
The dwelling builder also accepts optional inclusion flags; the dispatcher
passes these only to `resolve_dwellings`.
The emissions builder accepts `affected_dwellings=1`, supplied only by
`--type fire_emissions`. The selected module validates its source data,
prepares its calculations and returns a summary dictionary. Inventory builders
also acquire the existing cooperative database lock for applied runs and
commit their derived outputs together. The emissions builder uses the same lock
to register its literature references, then atomically replaces its generated
result file. The dispatcher only resolves the paths, selects the
registered function, handles CLI errors and prints the summary.

The preview/apply convention is adapted from the SF fire-event resolver. The
same preparation functions are used for both modes. Previews use a read-only
connection and a consistent read transaction. They perform the calculations,
but do not exercise database INSERT statements. Applied runs use the shared
file lock and a SQLite transaction throughout preparation and writing for
inventory outputs. Emissions preview is read-only. Its apply step writes only
bibliographic records and their source/log provenance to SQLite; all inventory
and calculated-result tables are preserved. It then publishes the JSON result.

---

## Current Model Type: `resolve_items`

Registered function:

- `scripts/inventory/resolve_item_properties.py: resolve_item_properties(db_path, *, apply=False)`

Required upstream stages:

- Initialise/migrate the IS inventory database to schema v7.
- Ingest the active `IS_item_material_inputs.xlsx` vocabulary.
- Ingest the active `IS_inventory_resolution.xlsx` rules (which may contain no rules).

The principal input tables are `materials`, `item_dictionary`,
`item_components`, `fixed_geometry` and `item_resolution_rules`. The resolver
also uses `sources` and `warning_definitions`. It does not require the
survey to be ingested.

### Direct item calculations

Each component has an input mass fraction `w`, material carbon fraction
`kgC_kg`, fossil/biogenic ratios of carbon, and optional material calorific
value. Component carbon calculations use `kgC_kg` directly; it already
accounts for the input dry-matter correction. Do not apply the correction twice.

Reference masses are resolved as follows:

| Input/method | Modelled reference mass | Unit |
|---|---|---|
| Specified mass | `item_mass_kg` | kg per reference unit |
| Sheet geometry | density × thickness × coverage fraction | kg/m2 |
| Frame geometry | density × stud width × stud depth | kg/m |
| Volumetric fuel | density / 1000 | kg/L |
| Mass-based reference (`kg`) without supplied mass | 1 | kg/kg |

A geometry-defined item must describe its single modelled material; a supplied
mass that conflicts with its calculated geometry mass is rejected. Composite
bulk density is not inferred. The reference mass of `covering_metal_wood`
represents the wood component only, following its input geometry and notes.
The unquantified non-combustible metal is not added as an assumed mass.

For each component:

```text
component_mass = reference_mass * mass_fraction
carbon_total = component_mass * kgC_kg
carbon_fossil = carbon_total * ratio_fossil
carbon_biog = carbon_total * ratio_biog
fire_load = component_mass * calorific_value_MJ_kg
```

Item totals aggregate the component contributions. Calculated calorific values
are mass-weighted material properties. No whole-item May calorific override is
applied. No combustion efficiency or emissions factors are applied here.
Complete mass-fraction vectors within 1e-6 of unity are normalised only for the
calculation; the original fractions remain in the staging table.

### Proxy resolution

Direct items are calculated first. Item-proxy dependencies are resolved as
needed, using the existing rule validation function from the ingestion stage.
For each target, all rules must use the same split basis and their original
fractions must sum to one within tolerance. Cycles and invalid references are
rejected. The target retains its own reference mass, not the proxy's mass.

- `mass`: calculated mass fractions equal the specified fractions (normalised
  for round-off only).
- `calorific`: calculated mass fractions are `(s_i / H_i) / sum(s_j / H_j)`,
  where `s` is the specified energy share and `H` is the proxy's MJ/kg.
  Positive shares require positive known calorific values. Zero-share proxies
  contribute zero mass; the calorific basis does not specify additional inert mass.
- `volume` and `item`: reserved; the numerical resolver rejects them explicitly.

A material proxy uses its material-specific properties. A whole-item proxy
uses its aggregated per-kg composition properties, not its whole-item stock
per reference unit. A partially represented physical composition (currently
mixed cladding) cannot serve as a whole-item proxy. Geometry-defined proxy
targets are not yet supported. No current rule requires them.

### Missing data

A known zero carbon fraction produces zero total, fossil and biogenic carbon,
even if mass is unknown or carbon-origin ratios are blank. Unknown combustible
contributions remain NULL. Known partial carbon contributions are retained in
the audit rows, but incomplete item totals remain NULL rather than being
summed as though complete. Carbon-origin totals can be independently unknown.

`mass_is_complete` describes physical mass coverage, not whether the modelled
carbon stock is complete. The status `direct` means that all three carbon
stocks can be calculated without a proxy rule; it does not imply that the
input properties are independently validated. `assumed` means carbon stocks
are calculated using a rule. `unresolved` means at least one of the three
required carbon stocks remains unknown. Missing optional calorific values do
not affect these statuses unless a calorific split requires them. An item
can remain in the model-facing tables with unresolved values and a warning;
subsequent dwelling modelling must check for these rather than treat NULL as zero.

### Model-facing output tables

- `item_carbon_stock`: one row per item, with resolved mass, energy and carbon
  per reference unit and its resolution status, method, notes and source IDs.
- `item_components_resolved`: one row per direct component or proxy contribution.
  Retains the calculated `mass_fraction`, resolved contribution properties,
  notes and either the original component number or rule ID. The original
  component fraction (`item_components.mass_contribution`) can be recovered
  through (`item_name`, `input_component_number`). The original proxy split
  basis and fraction can be recovered from `item_resolution_rules` through
  (`item_name`, `resolution_id`). Whole-item proxies have NULL `material_name`,
  linked to their rule instead.

The model-facing tables expose a single resolved value for each parameter.
Do not duplicate original input values in the derived tables: preserve them
in the staging tables and retain source links, resolution methods, notes,
completeness indicators and warnings for auditing. Schema v4 removes only
`split_basis` and `split_fraction` from `item_components_resolved`; the input
rule fields remain unchanged. This does not change the numerical calculations.

The two tables are replaced together on each applied run. Ingestion of changed
vocabulary or item-resolution rules invalidates them in dependency order.
An applied item-property rebuild also clears the dependent resolved dwelling
snapshot and all four statistical outputs, so they must be rebuilt in order.
Input records are never rewritten by this modelling action.

### Warning tracking

A rule's explicit `warning_code`, when supplied, is looked up in
`warning_definitions`. In the absence of a code the resolver uses
`item_composition_proxy` for an assumed composition. An unresolved carbon
estimate generates `item_carbon_unresolved`. These two generic fallback
codes are inserted only when needed on an applied run; existing definitions
are not overwritten. No warning is produced solely for missing physical mass
of a known non-combustible, missing optional calorific values, or missing
calorific metadata. The specific modal-proxy warning can be defined in the
future warning workbook and selected in the cupboard rule.

Each applied run generates a unique `run_id`; structured warnings are appended
to the existing `warnings` table with `stage = item_resolution` (the internal stage identifier is unchanged). Multiple rules
with the same warning code for an item yield one warning, with source-row
references retained in its resolution text. Historical warnings remain after
rebuilds and input invalidation; use `item_carbon_stock.warning_codes` for current
item flags and the printed run ID for the current run's warning records. No
separate model-run table or historical stock snapshots are introduced.

---

## CLI and Verification

Preview:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items
```

Apply:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items --apply
```

Check database status:

```powershell
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

The available v5 workbook and seven-rule resolution workbook produced 46 item
rows (42 direct, 4 assumed, 0 unresolved), 69 contribution rows, five incomplete
physical masses and two unknown fire loads. Four proxy warnings were generated
in the first applied run. The preview did not modify the database.

Repeat builds replace the 46 and 69 derived rows; warning history is appended.
The initialisation schema is v7. No additional external packages or path
configuration changes are required.

## Adding a New Model Type

1. Create a module implementing the modelling build function.
2. Import the function in `scripts/model.py` and register it in `MODELLERS`.
3. Ensure the source and target tables exist in the selected database.
4. Document the model-specific calculations and summary dictionary.

The shared path resolution, dispatcher, connection and lock helpers are reused.
The `inventory` action implements statistical inventory modelling below.
PMF-derived carbon-stock and fuel-load calculations are documented in
[intermediate_outputs.md](intermediate_outputs.md), and the emissions stage in
[emissions.md](emissions.md).

---

## Current Model Type: `resolve_dwellings`

Registered function:

- `scripts/inventory/resolve_dwelling_properties.py: resolve_dwelling_properties(db_path, *, apply=False, include_zero_areas=False, include_zero_items=False, include_all=False)`

### Required upstream stages

- Initialise or migrate to schema v7.
- Ingest the vocabulary, item and dwelling resolution workbooks and dwelling survey.
- Build `item_carbon_stock` using `resolve_items --apply`.

The resolver uses only the active staged database records. It does not read or
alter the Excel workbooks, perform carbon-stock aggregation, or create PMFs.

### Code-based mappings and adjustable parameters

Routine field associations, integer boolean conversion, supported resolution
methods, the source-area convention, the optional inclusion overrides and
fuel review thresholds are grouped near the start of the Python module.
The workbook-derived `dwelling_resolution_rules` table is joined to the three
rule detail tables using `rule_id`. Warning definitions, exclusion policies,
proxy item names, geometry parameters and energy source mappings are loaded
from their respective database tables. Detection of the data issue and the
implementation of the resolution method are code-based. The method identifier
in the rule must match the implemented method; an unsupported change or new
rule raises a clear error instead of silently mislabelling a calculation.

### Geometry and fixed combustible quantities

Recorded geometry is retained as supplied in staging. The resolved snapshot
uses zero for missing areas, with warnings and eligibility flags identifying
unquantified contributions. There is no imputation of missing geometry.

Let `A_floor`, `A_ext` and `A_int` denote recorded floor, external wall and
internal wall areas, respectively. The default recorded internal wall area
represents both partition faces. It is converted into a physical partition
area before calculating the internal framing length.

```text
A_roof = A_floor * roof_floor_area_ratio
A_external_plane = A_ext * (1 - external_opening_fraction)
A_partition_plane = (A_int / 2) * (1 - internal_opening_fraction)
A_internal_covering = A_partition_plane * internal_wall_faces
L_frame = A_plane / framing_spacing * (1 + framing_additional_fraction)
```

- The floor and roof covering quantities are the corresponding areas.
- The external covering quantity is the modelled external wall plane area.
- Internal covering quantity changes with `internal_wall_faces`; framing
  length does not. The recorded two-face convention is fixed in the code.
- Opening fractions default to zero. If adjusted, they modify the modelled
  wall plane for both the covering and simplified framing calculation.
- The recorded wall areas already reflect the source geometry. The height and
  storey count are retained as documented assumptions, not extra multipliers.
- An independently inferred partition count is not needed to calculate the
  framing or covering stock.

G03 and G04 set dependent quantities to zero when the respective main areas
are missing or zero. G05 applies to a NULL internal wall area or a zero
internal wall area when main geometry is unavailable or a covering/wooden
frame suggests partitions are present. With valid main geometry and neither
covering nor wooden framing reported, zero internal wall area is accepted as
absence of partitions (a necessary interpretation of the cleaned source).
All three rules mark the fixed inventory ineligible using the staged policies.

I05 and I06 use the workbook's metal and wood covering proxies, respectively,
only where the corresponding modelled covering area is positive. The
observed frame material is never replaced. I08 retains absence of wooden
framing with no frame proxy. I13 flags roof tyres reported without a positive
count; no quantity is invented. The raw `yes`/`no` fields are represented as
integer booleans (1/0/NULL) in the resolved table.

### Inferred partition counts

Partition inference reconstructs the source geometry convention; it does not
control the material quantities above. For a positive floor area and internal
wall area, calculate:

```text
ratio = wall_int_area_m2 / (2.4 * sqrt(area_floor_m2))
```

| Source ratio | `partition_count_min` | `partition_count_max` |
|---|---:|---:|
| 2 | 1 | 1 |
| 3 | 2 | 2 |
| 4 | 3 | 4 |
| 5 | 5 | 5 |
| 6 | 6 | 6 |

The source height of 2.4 m is fixed independently of adjustable modelling
parameters. A ratio must match within an absolute floating-point tolerance
of 1e-6; arbitrary ratios are not rounded to a category. Zero internal area
with positive floor area, no identified internal covering and an explicit
absence of wooden framing yields `(0, 0)`. Unsupported cases remain NULL.

Inference runs for every dwelling, outside the G05 warning branch. A valid
partition count remains available even when another geometry field is missing.
In particular, `BL6-0425` retains zero partitions despite missing external-wall
area. The `(3, 4)` pair is one ambiguous category; it is not an observed count
of 3.5 or a specified probability split. Keep the source term "partitions".

### Movable inventory quantities

The resolver reads the twelve movable count fields. The nine item families
with variant classifications are used directly; single-variant appliance
counts are associated with their canonical item names by a code-based mapping.

- I03 triggers when there is no positive movable count anywhere in a dwelling.
  Its default exclusion and movable statistical eligibility are independent
  of the availability of fixed or fuel inventory data.
- I04 uses the most common identified variant among positive-count dwelling
  observations for that item family (one vote per dwelling, not weighted by
  the number of items). A proxy specified in the ingested rule takes precedence
  if it belongs to the same family. Unknown and other compositions are not
  used as identified modal material proxies. If there is no unique defensible
  proxy, retain the unresolved observation and mark the category ineligible.
- I14 gives the recorded quantity precedence over the material classification.
  Blank or zero quantities contribute zero. No proxy quantity is assigned.
- Routine absent items receive zero quantities without warnings. Positive
  quantities of items with unresolved carbon properties are flagged and the
  relevant category is ineligible.

### Stored fuel quantities

The energy source is mapped through `energy_source_mapping` and quantity units
come from the item vocabulary. The four uses (cooking, heating, lighting,
other) do not constitute four independent inventories of the same fuel.

1. F04a: infer an unidentified positive cooking/heating source from an exact
   quantity match to the other cooking/heating observation for LPG or
   paraffin, provided no other identified fuel has the same positive quantity.
   Only original identified sources support inference (no chaining).
2. F04b: retain unresolved positive quantities as an audit contribution with
   NULL item and NULL resolved quantity (unknown unit); their carbon and
   calorific contribution is unquantified, treated as zero in a known subtotal.
   Mark the fuel category ineligible. An unidentified source without positive
   quantity does not create an assumed stock.
3. F08a: electricity is not a stored combustible fuel. A positive reported
   quantity generates a warning and a zero audit contribution.
4. Group identified stocks by `item_name` across all four uses. F01 records
   the common energy-source mapping. F07 counts identical positive quantities
   once and sums distinct positive quantities. The associated energy uses
   and quantities are retained in the resolved record and audit notes.
5. F05: if every associated quantity for a mapped fuel is missing, assign zero
   quantified contribution, warn and mark fuel inventory ineligible. F06: if
   at least one explicit zero exists and no positive quantity is available,
   retain zero with a warning. Positive stocks elsewhere for the same fuel
   suppress these missing/zero quantity warnings.
6. F08b: if distinct identified fuels have matching positive quantities,
   retain both and warn neutrally (no automatic exclusion).
7. F09: flag individual reported quantities meeting or exceeding 100 L LPG,
   20 L paraffin or 30 candles. Evaluate the original reported observations,
   not the sum of distinct quantities. These are diagnostic thresholds only;
   neither quantities nor inclusion criteria are changed. Thresholds and
   supporting citation keys are near the top of the resolver and documented
   in the F09 workbook rule. No threshold is assigned to wood or charcoal.

The fuel quantities remain in May's adopted physical units. No reinterpretation
of expenditure, conversion of suspected units or cap is applied. No fraction
of a shared stock is arbitrarily allocated to an individual energy use.

### Rule assignments and warnings

- `dwelling_resolved`: one row per dwelling, with geometry and integer
  booleans, category eligibility, default/effective exclusion flags and run ID.
- `dwelling_inventory_resolved`: one row per fixed/movable role, one row per
  identified reconciled fuel, and any necessary unresolved fuel audit rows.
  A NULL item name with zero quantity is a routine absent or zero-quantified
  contribution; NULL item/positive or unknown quantity requires the recorded
  warnings and eligibility to distinguish unresolved contributions.
- `dwelling_rule_assignments`: each applied rule has its own row. The principal
  rule on a contribution identifies its method. Multiple rules and diagnostic
  warnings are retained independently; G03/G04/G05 are linked to affected
  contributions as well as the dwelling, without duplicating the geometry
  warning history for each role.
- `warnings`: append-only history with `stage = dwelling_resolution`, the
  run ID and staged survey case/source provenance. The neutral `may_deviation`
  note is recorded for I06 and I14 as an indication of our modelling choices,
  not as a comparison against May's numerical results. Where a future input
  has an unresolved material or required item carbon property with no
  supported proxy, the generic fallback `dwelling_inventory_unresolved` is
  used, with category ineligibility. The definition is created only if needed.

### Statistical eligibility and output inclusion

The resolution workbook's `exclude_from_category_statistics` flag determines
which category becomes ineligible when a rule is triggered. The independent
`eligible_fixed`, `eligible_movable` and `eligible_fuel` flags are **not**
changed by whole-dwelling inclusion overrides.

The default whole-dwelling model excludes G03 and I03. Rule-driven optional
omissions are recorded as `omit_from_model_default` and `omit_from_model` in
the resolved tables. Dwelling-level omissions propagate to the contribution
flags. Category statistics must use the relevant eligibility flag, not the
whole-dwelling omission flag; otherwise valid inventories would be lost.

| CLI flag | Effect |
|---|---|
| No flag | Apply default rule-driven exclusions |
| `--include_zero_areas` | Override G03 whole-model exclusion |
| `--include_zero_items` | Override I03 whole-model exclusion |
| `--include_all` | Override optional rule-driven exclusions |

All 542 dwellings and their calculable contributions are stored in every run.
The optional flags do not suppress warnings, repair data or override essential
calculation/database errors.

### CLI

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type resolve_dwellings
python -m scripts.model --profile tom --db IS_inventory_db --type resolve_dwellings --apply
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

For example, preview all dwellings in the whole-dwelling model:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type resolve_dwellings --include_all
```

The applied resolver replaces the three resolved tables within one locked
transaction and appends the current warnings. Preview leaves the database
unchanged. Changed survey, vocabulary, item rules or dwelling rules invalidate
the derived dwelling snapshot through the existing dependencies. Each applied
dwelling rebuild also invalidates the four statistical outputs, including
pooled rows; run `inventory --apply` after the rebuild.

### Verification with the available input workbooks

| Metric | Test result |
|---|---:|
| Resolved dwellings | 542 |
| Default whole-dwelling inclusion | 396 |
| Fixed category eligible | 428 |
| Movable category eligible | 493 |
| Fuel category eligible | 414 |
| Resolved inventory rows | 11196 |
| Rule assignment rows | 2151 |
| Dwelling warnings on one applied run | 1213 |
| Included with `--include_zero_areas` | 493 |
| Included with `--include_zero_items` | 433 |
| Included with `--include_all` | 542 |

The counts depend on the active input data and rule policies. Tests use the
available workbooks and a temporary database, not the local Windows database.
Geometry formulas and covering-face sensitivity, modal proxy handling, fuel
reconciliation, ambiguous fuel matching, missing versus zero quantities,
threshold boundaries, preview, repeat builds, locking, transaction rollback
and integrity were checked. The separate `inventory` action builds PMFs from
this snapshot. Carbon-stock aggregation remains a subsequent modelling stage;
no actual combustion or emissions is calculated by this resolver.


---

## Current Model Type: `inventory`

Registered function:

- `scripts/inventory/build_inventory_distributions.py: build_inventory_distributions(db_path, *, apply=False)`

### Required upstream stages and outputs

Use schema v7 and a current resolved dwelling snapshot. The order is vocabulary
and rule ingestion, item resolution, survey ingestion, dwelling resolution,
then inventory distributions. The survey can be ingested before item resolution;
both must be available before dwelling resolution. The supplied v7 database
already contains the required resolved inputs, so its first inventory build
does not require a wipe, migration or repeated ingestion.

The builder reads `item_dictionary`, `settlements`, `dwelling_resolved`,
`dwelling_inventory_resolved` and rule provenance. It preserves the existing
quantities, category eligibility, warning history, inventory roles and fuel
uses. It does not repeat geometry calculations, fuel reconciliation or proxy
resolution.

| Output table | Contents |
|---|---|
| `item_quantity_pmf` | Distinct per-dwelling item quantities and their frequencies/probabilities |
| `item_quantity_summary` | Sample size, occurrence, unconditional and positive-quantity statistics |
| `dwelling_geometry_pmf` | Distinct area values or atomic partition-bound pairs |
| `dwelling_geometry_summary` | Sample size and lower/upper summary values |

Every build prepares settlement-specific results and pooled results together.
`settlement_code IS NULL` identifies the pooled survey, without adding an
artificial settlement to `settlements`. Use the stored settlement code to
select a particular settlement after building.

### Item observations and eligible populations

The grouping is `settlement_code × item_category × item_name`, retaining the
item's `reference_unit`. The dictionary's existing category field is `type`;
the builder reads it as `item_category`, using the same three category values
as the resolved and statistical tables.

| Item category | Base population |
|---|---|
| `item_fixed` | `dwelling_resolved.eligible_fixed = 1` |
| `item_movable` | `dwelling_resolved.eligible_movable = 1` |
| `item_fuel` | `dwelling_resolved.eligible_fuel = 1` |

Within each eligible dwelling, sum the resolved contributions for an item
before counting its frequency. For example, one `frame_wood` observation can
combine external-wall, roof and internal-wall roles. The original role rows
remain available for auditing and later joint inventory modelling.

Include every dictionary item in its category, including items absent from
all eligible dwellings. An eligible dwelling without that item contributes a
zero. An excluded or unresolved observation is not a known absence:

- Whole-dwelling `omit_from_model_default` and `omit_from_model` flags are not
  statistical filters. These flags propagate to contribution rows and can
  coexist with useful observations in other categories.
- Explicit item-scope exclusions are identified through all rule assignments
  and the rule's scope/default-exclusion fields, not just the contribution's
  principal `rule_id`. If any contribution is excluded, remove that entire
  dwelling/item observation from the denominator; do not keep an incomplete
  sum from its remaining roles.
- A known item with a NULL quantity is likewise unquantified for that
  dwelling/item. The builder reports these observation exclusions. Individual
  item sample sizes can therefore be smaller than the category base population.
- A NULL item name with zero quantity is a routine zero contribution. A
  positive or NULL quantity with no identified item in an eligible category
  is an inconsistent unresolved input and stops the build instead of creating
  assumed absences.

The existing whole-dwelling inclusion overrides are accepted only by
`resolve_dwellings`. They do not repair quantities or alter category eligibility,
and are not options for `inventory`. Diagnostic warnings such as high fuel
quantity do not automatically exclude observations.

### Empirical PMFs and item summaries

Use distinct resolved quantity totals as the support. Counts, m², metres,
litres and kg are retained in their existing units. There is no fixed 0–10
support, binning, smoothing, fitted distribution or rounding of quantities.
For a support value `q`, its probability is the number of eligible dwelling
observations at `q` divided by the item's `n_observations`.

| Summary field | Definition |
|---|---|
| `n_observations` | Number of usable dwelling/item observations, including absence zeros |
| `n_present` | Number with quantity greater than zero |
| `occurrence_probability` | `n_present / n_observations` |
| `quantity_mean` | Mean including zeros; equivalently `sum(q * probability)` |
| `quantity_mean_if_present` | Mean among positive quantities only |
| `quantity_mode` | Most frequent quantity, with the smallest value chosen on a tie |
| `quantity_mode_if_present` | Most frequent positive quantity, subject to the convention below |
| `quantity_q25`, `quantity_median`, `quantity_q75` | Inverse empirical CDF quantiles |
| `quantity_max` | Largest observed quantity |

For the conditional mode, choose the smallest tied positive mode, except that
several distinct positive values occurring once each have no informative mode
and yield NULL. A single positive support value is its own conditional mode,
even if observed only once. Conditional mean and mode are NULL when no
positive observations exist.

For a requested probability `p`, the inverse empirical CDF selects the first
support value whose cumulative frequency reaches `ceil(p * n_observations)`.
This retains observed quantities, including zeros, and does not interpolate
between count-centred bins. With a positive sample size and no occurrences,
the PMF has probability one at zero and unconditional statistics are zero.
With no eligible observations, retain the summary with `n_observations = 0`
and `n_present = 0`, set calculated statistics to NULL, and write no PMF rows.

Pooled distributions combine settlement frequencies and eligible denominators.
They are not unweighted averages of settlement probabilities. Pooled summaries
are calculated from the combined observations, including conditional statistics
and quantiles, rather than averaging the settlement summaries.

### Geometry distributions and bounded partitions

Geometry uses a separate valid population for each parameter:

| Parameter | Included observations |
|---|---|
| `area_floor_m2` | Positive floor areas |
| `wall_ext_area_m2` | Positive external-wall areas |
| `wall_int_area_m2` | Positive areas, plus zero areas with inferred partition bounds `(0, 0)` |
| `partition_count` | Non-NULL inferred partition-bound pairs |

These populations are independent of `eligible_fixed` and whole-dwelling
omissions. A valid zero internal area is retained even when G05 also applies
because other geometry is missing. Unknown zeros are excluded. The supplied
snapshot has 433 floor, 430 external-wall, 433 internal-wall and 433 partition
observations; these counts are data-dependent, not fixed modelling constants.

For exact areas, `value_min = value_max`. The partition pair `(3, 4)` remains
one support category with one frequency. Means use frequency-weighted lower
and upper endpoints. Quantiles select an ordered support category by inverse
CDF and retain its two endpoints. The mode selects the most frequent category,
choosing the smallest category on a tie; its bounds describe that category,
not an estimated split between three and four partitions. Maximum bounds
come from the highest observed category. For exact observations, corresponding
summary bounds coincide. An empty geometry population has a zero-size summary
with NULL statistics and no PMF rows.

### Preview, apply and invalidation

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type inventory
python -m scripts.model --profile tom --db IS_inventory_db --type inventory --apply
```

Preview prepares and validates the distributions in a read-only transaction.
Apply acquires the existing cooperative lock, opens a `BEGIN IMMEDIATE`
transaction and replaces all four tables together. Repeated builds replace
the snapshot, including pooled rows. Failure rolls back the replacement.
The numerical build does not append warnings or modify resolved observations.

`statistical_outputs.py` provides one shared invalidation helper. All four
statistical tables are cleared in the upstream caller's transaction when any
of these inputs or resolved snapshots are replaced:

| Changed or rebuilt stage | Rebuild after that action |
|---|---|
| Vocabulary or item rules | `resolve_items`, then `resolve_dwellings`, then `inventory` |
| Survey or dwelling rules | `resolve_dwellings`, then `inventory` |
| Applied item resolution | `resolve_dwellings`, then `inventory` |
| Applied dwelling resolution | `inventory` |

Identical active workbooks skipped by ingestion do not invalidate outputs.
Preview does not invalidate them, and failed upstream replacements roll back
the invalidation. Statistical rows need explicit clearing because they have
no dwelling foreign key to cascade from; this includes the pooled rows with
NULL settlement codes. See [quick_run.md](../quick_run.md) for the reusable
database check.

### Interpretation and subsequent modelling

These are empirical distributions for the surveyed eligible observations.
Report sample sizes by category and settlement; missingness and exclusions
can produce different samples for fixed, movable and fuel results. The pooled
survey mix is not automatically representative of all informal settlements
in the Western Cape or South Africa.

Recorded zeros are handled according to the agreed resolution conventions.
Some may originate from missing responses in the cleaned survey, so a modelled
zero should not invariably be described as a confirmed physical absence.
Fuel quantities are survey-based proxies for stored inventory, not measurements
of stock present at the time of a fire. Preserve the diagnostic thresholds and
source citations in the resolution workbook; no extra fuel quantities are
inserted by the statistical stage.

Positive-quantity conditioning answers questions such as quantity among gas
users. It does not automatically select a combination of `energy_uses`, such
as heating and cooking together. Use the dwelling-linked resolved records for
settlement, role and fuel-use interrogation; the basic tables do not enumerate
every possible conditional subset.

Marginal PMFs retain occurrence and quantity information but do not preserve
item co-occurrence. Keep the dwelling-linked inventory for later modelling of
correlations and complete dwelling distributions. Sums of item means give the
corresponding expected total when the population interpretation is appropriate;
combining estimates from different eligible samples requires explanation.
Sums of item Q25 or Q75 values are not generally the quartiles of a dwelling
total. Q25–Q75 describes empirical variation, not a confidence interval for
the mean. For multiple dwellings, the mean can scale with dwelling count;
scaled per-dwelling quartiles are scenarios, not generally quantiles of a sum.

Carbon-stock aggregation now produces stored intermediate outputs from these
PMFs. The emissions stage uses those stored stocks with explicit carbon
participation and CO2-allocation factors, retaining fossil and biogenic
contributions. Joint predictive distributions and observed event predictions
remain future work. Complete-oxidation potential is carbon × 44/12; the current
sensitivity scenarios apply their factors before this molecular conversion.
They do not represent observed incident emissions, all greenhouse gases or
embodied replacement emissions. Detailed comparison with May's fuel-load results is
also deferred. The `may_deviation` flag marks currently identified differences;
an untagged record is not proof of equivalence with May's calculations.

---

## Current Model Type: `fire_emissions`

Registered function:

- `scripts/fire/build_fire_emissions.py: build_fire_emissions(db_path, *, apply=False, affected_dwellings=1)`

The required input is a current, applied carbon-stock snapshot in
`dwelling_item_carbon_stock` and `dwelling_carbon_stock`. The input loader
checks its provenance, current PMF/property signature, coverage, samples,
statuses, aggregate identities and carbon balance. Emissions values are
calculated from these stored outputs; the model does not reconstruct stocks
from individual survey records or impose a common complete-case population.

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions
python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply
```

`DEFAULT_SCENARIOS` in `scripts/fire/emission_parameters.py` defines the lower,
central and upper carbon-participation and CO2-allocation assumptions. The
species module applies `carbon stock * participation * CO2 allocation * 44/12`
to each carbon origin. The optional `--dwellings N` scales a separate
hypothetical-event expectation while leaving per-dwelling outputs unchanged.
No CO factor, sigmoid, annual event frequency or wall-dependent ventilation
coefficient is inferred.

Apply writes `<database directory>/model_outputs/<database stem>_fire_emissions.json`.
This generated model output contains parameters, citation keys, provenance
and calculated results. It is not an ingestion input or test file and should
not be edited by hand. Apply also registers `RID2025` and `HOL2023` in the existing
`literature_sources` catalogue, with DOI links in `URL` and a dedicated
`emission_parameters` source record. Identical repeated registrations make no
database changes. No new database, schema migration or inventory rebuild is
required. Preview and reporting remain read-only.

Reporting uses `--stage emissions` or `--stage all`. It requires the generated
snapshot, rejects stale carbon inputs or changed parameters and never reruns
the emissions calculation. Rebuild emissions after changing assumptions or
rebuilding its source carbon snapshot. See [emissions.md](emissions.md) for
source DOI links, transfer limitations, statistical interpretation, optional
event examples and worksheet names. Automated `test_` scripts are optional
verification tools, not runtime dependencies.
