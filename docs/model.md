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

The current module interface is `builder(db_path, *, apply=False)`.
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

- Initialise/migrate the IS inventory database to schema v4.
- Ingest the active `IS_item_material_inputs.xlsx` vocabulary.
- Ingest the active `IS_inventory_resolution.xlsx` rules (which may contain no rules).

The principal input tables are `materials`, `item_dictionary`,
`item_components`, `fixed_geometry` and `item_resolution`. The resolver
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
  basis and fraction can be recovered from `item_resolution` through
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
The initialisation schema remains v3. No additional external packages or path
configuration changes are required.

## Adding a New Model Type

1. Create a module implementing the modelling build function.
2. Import the function in `scripts/model.py` and register it in `MODELLERS`.
3. Ensure the source and target tables exist in the selected database.
4. Document the model-specific calculations and summary dictionary.

The shared path resolution, dispatcher, connection and lock helpers are reused.
Dwelling inventory resolution, dwelling carbon-stock calculation, statistical
inventory modelling and fire emissions remain subsequent stages.
