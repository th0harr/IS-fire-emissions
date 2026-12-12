# Modelling System Architecture

This document describes the internal modelling framework used by
`scripts/model.py`, adapted from the SF project. Each model type is implemented
as a separate module and registered in the `MODELLERS` dictionary.
Reporting remains separate from model building.

---

## Path Resolution

`scripts/model.py` resolves the database path from `config/local_paths.yaml`:

- `--profile` selects the local SharePoint root.
- `--db` selects the database handle from `db_roots`.
- `--type` selects the modelling action from `MODELLERS`.
- `--apply` writes the derived tables; without it, the command previews the build.

No raw-data path is resolved by the model dispatcher. Modelling uses staged
SQLite inputs. There are no SF-specific modelling registrations or `--assumed`
arguments in the current IS wrapper.

## Internal Model Module Interface

The common module interface is `builder(db_path, *, apply=False)`.
The dwelling builder also accepts optional inclusion flags; the dispatcher
passes these only to `resolve_dwellings`.
The selected module is responsible for validating its schema and source data,
preparing the calculations, acquiring the existing cooperative database lock
for applied runs, committing its derived outputs together, and returning a
summary dictionary. The dispatcher only resolves the paths, selects the
registered function, handles CLI errors and prints the summary.

The preview/apply convention is adapted from the SF fire-event resolver. The
same preparation functions are used for both modes. Previews use a read-only
connection and a consistent read transaction. They perform the calculations,
but do not exercise database INSERT statements. Applied runs use the shared
file lock and a SQLite transaction throughout preparation and writing.

---

## Current Model Type: `resolve_items`

Registered function:

- `scripts/inventory/resolve_item_properties.py: resolve_item_properties(db_path, *, apply=False)`

Required upstream stages:

- Initialise/migrate the IS inventory database to schema v6.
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
vocabulary or resolution rules invalidates them in dependency order. Input
records are never rewritten by this modelling action.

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
The initialisation schema is v6. No additional external packages or path
configuration changes are required.

## Adding a New Model Type

1. Create a module implementing the modelling build function.
2. Import the function in `scripts/model.py` and register it in `MODELLERS`.
3. Ensure the source and target tables exist in the selected database.
4. Document the model-specific calculations and summary dictionary.

The shared path resolution, dispatcher, connection and lock helpers are reused.
Dwelling carbon-stock calculation, statistical inventory modelling and fire
emissions remain subsequent stages.

---

## Current Model Type: `resolve_dwellings`

Registered function:

- `scripts/inventory/resolve_dwelling_properties.py: resolve_dwelling_properties(db_path, *, apply=False, include_zero_areas=False, include_zero_items=False, include_all=False)`

### Required upstream stages

- Initialise or migrate to schema v6.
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
the derived dwelling snapshot through the existing dependencies.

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
and integrity were checked. Carbon-stock aggregation and PMF generation remain
subsequent modelling stages; no actual combustion or emissions is calculated
by this resolver.
