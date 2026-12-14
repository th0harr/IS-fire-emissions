# Install and run the IS reporting update

## Install the five runtime files

Extract `IS_reporting_outputs_update.zip` and copy its files into the existing
`IS-fire-emissions` project root, preserving the supplied folder paths. Replace
the matching files and keep the rest of the project in place.

| File | Purpose |
|---|---|
| `scripts/fire/model_report.py` | Report entry point and stage dispatcher |
| `scripts/fire/inventory_report_outputs.py` | Stored carbon, energy and density table preparation |
| `scripts/fire/fire_report_output.py` | Excel workbook formatting |
| `scripts/fire/fire_report_plots.py` | Interactive figures and PNG/PDF export |
| `scripts/fire/report_styles.py` | Shared output-type colours |

The package also includes the updated numbered command cheat sheet and the two
reporting documents under `docs/`. Test scripts are kept separate from the main
package and are not required to run the report. The
existing Python environment, openpyxl workbook writer, Matplotlib plotting
library and path-configuration loader are retained; this update introduces no
new runtime dependencies.

## Prerequisites

Use the current IS schema-v8 database with populated item-quantity/geometry
PMFs and the four intermediate output tables:

- `dwelling_item_carbon_stock`
- `dwelling_carbon_stock`
- `dwelling_item_fuel_load`
- `dwelling_fuel_load`

For an already populated, current v8 database, no further initialisation,
re-ingestion or PMF rebuild is needed before running the report.
The item-only stage can still be used independently of later calculated outputs.
If a later upstream change invalidates results, the report identifies the
required rebuild rather than recreating model outputs during export.

## Normal command

From the project root, with the usual virtual environment active:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write
```

This writes a single combined workbook and all four groups of figures. The
read-only command leaves the database unchanged.

For the workbook alone:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write tables
```

For figures alone:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write plots
```

Omit `--write` for terminal output. Add `--plots` to display the selected figures
interactively. The default stage remains `inventory`; request `all` explicitly
for the combined report.

## Selecting outputs

Use one or more stage names after a single `--stage` option:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage carbon_stock --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load_density --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load fuel_load_density --write
```

All selected stages join the same workbook for that run. Their plot files still
use separate output-type subfolders.

## Where the outputs go

Each export creates a new timestamped directory under `outputs/`, using the
existing `model_report_YYYY_MM_DD_HHMM` UTC naming convention. A numeric suffix
handles repeated exports within the same minute.

| Location inside the run directory | Contents |
|---|---|
| `fire_model_report.xlsx` | Combined workbook for the selected stages |
| `item_quantities/` | Three pooled quantity figures |
| `carbon_stock/` | Nine pooled carbon figures and one settlement summary |
| `fuel_load/` | Three pooled energy figures and one settlement summary |
| `fuel_load_density/` | One settlement density summary |

With all stages selected, the expected output is **one 20-sheet workbook and
18 figures**, each figure supplied as a PNG and PDF. Partial-stage runs include
only the selected output tables and figures, plus their report metadata.

The original item-count sheets remain blue. Carbon sheets are orange, fuel-load
sheets purple and density sheets a lighter purple. Every table header matches
its worksheet tab colour. The sheet prefixes identify the output type even
when colour is unavailable.

## Interpretation and traceability

Expected values include valid absence zeros. Item figures retain the existing
mean bar with a separate conditional quartile/median row. Conditional carbon
and energy statistics use positive item quantity as the presence criterion,
so a present item can have valid zero carbon or energy.

The density report uses each category's independently eligible PMF mean and the
matching mean valid positive floor area. It places the four separate sample
sizes beneath the headers and labels the measure as modelled density for a
representative dwelling. No aggregate density quartiles are inferred.

The Report summary sheet records source/build metadata and output completeness.
See `docs/inventory_reporting.md` for the full table, plot, population and
provenance conventions. The command cheat sheet remains a plain Markdown
reference; commands are copied into the terminal individually.
