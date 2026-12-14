# IS inventory-output reporting

The report combines item quantities, carbon stocks, fuel loads, representative
fuel-load density and CO2 emissions scenarios in one Excel workbook. It retains the Scottish Fire separation
between report preparation, workbook formatting and plotting. The database is
opened read-only, and reporting does not modify its inputs, PMFs or calculated
results.

Item quantities and dwelling geometry come from the existing PMF and summary
tables. Carbon and energy outputs come from the stored schema-v8 intermediate
results. Emissions come from the generated, applied emissions snapshot. The
reporting layer presents those calculations; the modelling modules continue to
own the carbon-stock, fuel-load and emissions methods.

## Commands

Run commands from the project root with the usual virtual environment active.
The default stage remains `inventory`, preserving the existing item-report
workflow. Available stage names are:

| Stage | Contents |
|---|---|
| `inventory` | Item quantities and dwelling geometry |
| `carbon_stock` | Total, fossil and biogenic carbon stock |
| `fuel_load` | Expected combustible energy |
| `fuel_load_density` | Modelled energy per square metre of floor area |
| `emissions` | Direct CO2 expectations and sensitivity scenarios, with fossil/biogenic separation |
| `all` | All five stages in the same report |

### Combined report

First apply the emissions model if its generated result is missing or stale:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply
```

This reads the existing carbon results, registers its literature references in
the existing catalogue, and saves a generated JSON output. It preserves all
inventory inputs and carbon/fuel results. See [emissions.md](emissions.md) for assumptions,
provenance, optional event size and the file location. `--stage all` now requires
this applied emissions result as well as the existing inventory outputs.

Write one workbook and all selected PNG/PDF figures:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write
```

Print the report in the terminal without creating output files:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all
```

Write only the workbook or only the figures:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write tables
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write plots
```

### Individual or selected outputs

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage carbon_stock --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load_density --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load fuel_load_density --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage emissions --write
```

Multiple stage names follow a single `--stage` option. The report uses a stable
output-type order regardless of the order typed in the command. The previous
four-stage report can be selected explicitly without requiring emissions:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory carbon_stock fuel_load fuel_load_density --write
```

The existing item-count commands remain available:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --plots
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --write
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --write tables
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --write plots
```

`--plots` displays the selected figures interactively. It can be used without
file export or combined with `--write`:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load_density --plots
```

## Workbook and plot organisation

Every write creates a new `outputs/model_report_YYYY_MM_DD_HHMM/` directory.
The established SF UTC timestamp convention is retained. If a name already
exists, the writer adds a numeric suffix instead of replacing that report.

The combined `fire_model_report.xlsx` sits at the root of that run directory.
Figures are separated by output type:

| Folder | Figures when all stages are selected |
|---|---|
| `item_quantities/` | Three pooled item-quantity figures: fixed, movable and stored fuels |
| `carbon_stock/` | Nine pooled item figures: total, fossil and biogenic carbon for each category; plus a settlement summary |
| `fuel_load/` | Three pooled item-energy figures plus a settlement summary |
| `fuel_load_density/` | One settlement density summary |
| `emissions/` | Three total-CO2 item figures, three combined biogenic/fossil item figures, a central settlement summary, a pooled inventory-type comparison and a separate sensitivity-scenario comparison |

The complete five-stage report creates **27 figures**, each saved as both a
**300 dpi PNG** and a **vector PDF**. Filenames and figure titles identify the
output type. The workbook remains a single file even though the figures use
separate folders.

`emissions_pooled_by_inventory_type` compares fixed combustibles, movable items,
stored fuels and the whole-dwelling total using the stored pooled central-scenario
means. Biogenic CO2 is dark green, fossil CO2 is dark red, and their combined
value is labelled in blue. Each category retains its own eligible sample size;
the total displays the separate fixed/movable/fuel counts. The total combines
category means and has no inferred aggregate quartiles. This extra figure uses
the existing `emissions_summary` data and adds no worksheet. It is regenerated
by the usual reporting command; no model rebuild is needed for this plot change.

With all five stages selected, the workbook has **29 worksheets** by default;
an optional hypothetical-event sheet makes **30 worksheets** when the applied
emissions model uses `--dwellings` greater than one. The previous four stages retain their
20 worksheets:

| Output type | Worksheets | Tab and table-header colour |
|---|---|---|
| General | Report summary; Dwelling geometry | Grey, `808080` |
| Item quantities | `item_fixed`, `item_movable`, `item_fuel`, `item_pooled`, `item_all_stats` | Blue, `4472C4` |
| Carbon stock | `carbon_summary`, `carbon_fixed`, `carbon_movable`, `carbon_fuel`, `carbon_pooled`, `carbon_all_stats` | Orange, `ED7D31` |
| Fuel load | `fuel_summary`, `fuel_fixed`, `fuel_movable`, `fuel_stored`, `fuel_pooled`, `fuel_all_stats` | Purple, `8064A2` |
| Fuel-load density | `fuel_density_summary` | Light purple, `B8A4CE` |
| Emissions | `emissions_summary`, `emissions_fixed`, `emissions_movable`, `emissions_fuel`, `emissions_pooled`, `emissions_all_stats`, `emissions_scenarios`, `emissions_parameters`, `emissions_provenance`; optional `emissions_event` | Green, `70AD47` |

Each worksheet's tab and table-header fill use exactly the same colour.
Sample-size rows use a pale tint of that colour. The existing Calibri font,
section titles, wrapped labels, number formats, freeze panes and print setup
are retained.

## Reading the tables

### Item quantities and item-based carbon/energy

The category comparison sheets retain the original layout: items down the rows,
pooled and settlement values across the columns, and the category's eligible
sample size immediately below each table header. The carbon category sheets
contain separate sections for total, fossil and biogenic carbon.

Detailed pooled and all-settlement tables retain the actual item denominator,
positive-observation count, occurrence probability, unconditional mean and the
available unconditional/conditional statistics. Carbon and fuel results retain
their completeness status and notes. Where item-specific exclusions make an
item denominator smaller than its category population, the detailed statistics
and comparison-cell notes keep that distinction visible.

| Statistic | Population and meaning |
|---|---|
| Eligible observations, `n_observations` | Eligible dwelling/item observations, including valid absence zeros |
| Positive observations, `n_present` | Observations with item quantity greater than zero |
| Occurrence probability | Positive observations divided by eligible observations |
| Unconditional mean | Expected quantity, carbon or energy across the eligible item population |
| Mean if present | Mean among observations with positive item quantity |
| Q25, median and Q75 if present | Distribution statistics conditional on positive item quantity |

For carbon and energy, presence is still defined by the **item quantity**, not
by the converted output value. A present item can have zero fossil carbon,
biogenic carbon or energy. Its conditional output statistics can legitimately
be zero. An item with no occurrences has no conditional distribution, so its
conditional fields remain blank.

Valid absence zeros remain included in all expected values. Unknown values are
not converted to zero. A population with no eligible observations has `n = 0`
and blank statistics. Excel keeps values numeric, including zeros and small
positive values, while missing values remain blank.

Item quantities retain their native `reference_unit`: item, m², m, L or kg.
Carbon results use kgC per representative dwelling; energy results use MJ per
representative dwelling. The model has already applied the material and
reference-unit conversions before reporting.

### Category and whole-dwelling summaries

The carbon and fuel-load summaries retain `n_fixed`, `n_movable` and `n_fuel` as
three separate rows directly beneath the table headers. Whole-dwelling estimates
combine the expected category contributions without inventing a shared sample
size. Totals retain independently known components; an unknown required
contribution leaves its affected total blank.

The pooled estimates come from the existing pooled distributions. They are not
an unweighted average of settlement means or settlement densities. Category
populations remain independent of the resolver's optional whole-dwelling
omission flags.

No aggregate median or quartiles are produced by adding item-level quartiles.
The summary tables and settlement figures present the stored expected values.

### Fuel-load density

The density summary has four sample-size rows immediately beneath its headers:
`n_fixed`, `n_movable`, `n_fuel` and `n_floor_area`. It then shows the expected
category and whole-dwelling energy, mean positive floor area and modelled density.

For each settlement, the model uses:

```text
fuel_load_density_MJ_m2 = expected_fuel_load_MJ / representative_floor_area_m2
```

Each inventory category retains its own eligible sample. The denominator is
the matching settlement's mean valid positive floor area, with its own sample
size. Valid zero stored-fuel contributions remain included in the energy mean.

The measure is labelled **modelled fuel-load density of a representative
dwelling**. It is a ratio of estimated mean energy to mean floor area. It does
not represent the arithmetic mean of individual dwelling energy/area ratios.
A complete energy estimate can have unavailable area and therefore blank
density. Known zero energy with valid positive area gives zero density.

### Emissions scenarios

The main emissions comparison and item-statistic tables use the central
emissions scenario. They retain the existing category sample rows, pooled and
settlement columns, total/fossil/biogenic sections, valid absence zeros and
item-quantity definition of presence. Values are kg CO2 per representative
dwelling; CO is unestimated and total CO2 is not CO2-equivalent.

`emissions_scenarios` presents lower, central and upper expected values under
different combustion assumptions. These are sensitivity scenarios, not
quartiles or probable bounds. `emissions_parameters` records their factors and
source limitations, with a single `Citation key` column linked to the database's
`literature_sources` table. Full DOI/URL details remain in that catalogue rather
than the output worksheets. The separate `emissions_provenance` sheet records the model
method, build and source carbon provenance in a readable two-column layout. The optional
`emissions_event` sheet uses the affected-dwelling count supplied to the model;
all other tables remain per dwelling. It does not infer event frequency or
annual emissions. See [emissions.md](emissions.md) for the complete definitions.

## Reading the figures

All item figures use the established horizontal layout. Item labels remain on
the vertical axis; quantities, carbon or energy are on the horizontal axis.
A darker bar shows the unconditional mean. A separate, lighter row beneath it
shows the conditional Q25–Q75 range with a median tick. The two rows describe
different populations; the conditional interval is not an error bar centred
on the unconditional mean.

Conditional quartiles follow the existing inverse empirical CDF convention:
the first observed support value whose cumulative frequency reaches the
requested fraction of the positive population, without interpolation. For
carbon and energy, the report reads these converted statistics from the stored
intermediate results. It does not reconstruct a new distribution of survey
carbon or energy totals.

Item-quantity figures retain separate panels for native units. Carbon and
energy figures use their output units throughout. Occurrence annotations still
show the positive count and eligible count. Zero-width conditional intervals
are represented by the median tick, including valid conditional output zeros.

The settlement summary figures use horizontal stacked bars for fixed, movable
and stored-fuel contributions. The density segments use the stored category
energy/area contributions, which add to the whole-dwelling density when all
required values are known. Pooled results are identified explicitly.

There are no quartile or confidence-interval bars on the aggregate density
figure. The current intermediate tables contain representative point estimates,
not a joint dwelling-density distribution. Incomplete contributions remain
visibly unavailable rather than being drawn as an apparently complete zero.

Geometry summaries continue to retain their own valid populations. The
ambiguous partition category `(3, 4)` stays bounded; reporting does not invent
an exact count or split its frequency between three and four partitions.

Central-scenario total-CO2 item figures retain the horizontal mean and separate
conditional-quartile layout, using dark/light blue. Combined biogenic/fossil
figures use four rows per item: biogenic mean and conditional median/range in
dark/light green, followed by fossil mean and conditional median/range in
dark/light red. Each item has one shared label and presence annotation, at their
existing font sizes; thinner bars and smaller mean labels keep the combined
figure on one page. Item order follows total central mean, matching the total
figure. The total-CO2 settlement and scenario summaries also use blue shades.
Worksheet tab/header colours remain unchanged. Those quartiles describe inventory variation with
the central emission factors held fixed. Parameter sensitivity is shown in a
separate lower/central/upper comparison figure, without presenting the scenario
range as a confidence interval or an item-distribution quartile range.

## Source validation and provenance

The report checks the required source tables and current model outputs before
exporting. Stored detail and aggregate rows must form a consistent build for
their output family. Their deterministic input signatures are checked against
the current relevant PMFs, properties and population metadata. A missing or
stale calculated snapshot produces a clear rebuild instruction instead of
silently mixing incompatible inputs and results.

The Report summary sheet records the requested stages, input populations,
source tables, statistical conventions, output build identifiers, build times,
input signatures and completeness counts. Separately rebuilt output families
can have different build identifiers; their relevant input signatures must
still match the current inputs.

For emissions, the reader also verifies the generated JSON result signature,
current source carbon snapshot, current scenario definitions and the matching
literature catalogue records. A changed
carbon build or parameter setting requires a new `fire_emissions --apply` run.
The report never recalculates or silently updates this generated model output.

The workbook and plot writers consume the same prepared report tables. They
do not query SQLite, re-resolve quantities or alter eligibility. No model
results are recomputed or written by the reporting command.

When upstream data have changed, rebuild the relevant upstream stages before
reporting. If the PMFs are current and only the intermediate results need
building, run:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs --apply
```

If the PMFs have been invalidated, rebuild them after resolving the updated
inputs, then rebuild the intermediate outputs:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type inventory --apply
python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs --apply
```

These rebuild commands are not needed for the already populated, current v8
database. After rebuilding carbon, refresh emissions before selecting that
stage or `all`:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply
```

Reporting itself requires no schema change or full database rebuild.

## Script responsibilities

| Script | Responsibility |
|---|---|
| `scripts/fire/model_report.py` | Existing report entry point, inventory tables, stage selection and export/plot dispatch |
| `scripts/fire/inventory_report_outputs.py` | Read-only preparation of stored carbon, fuel-load and density report tables |
| `scripts/inventory/output_validation.py` | Shared validation of stored inventory output families |
| `scripts/fire/build_fire_emissions.py` | Load and validate the generated emissions snapshot for reporting; the modelling command separately owns calculation and persistence |
| `scripts/fire/emission_report_outputs.py` | Arrange validated emissions outputs and parameter provenance in the shared report-table contract |
| `scripts/fire/fire_report_output.py` | Shared Excel formatting and workbook output |
| `scripts/fire/fire_report_plots.py` | Shared figure construction, display and PNG/PDF exports |
| `scripts/fire/report_styles.py` | Output-type colours shared by the workbook and figures |

The main installation package contains these runtime changes and the reference
documents. Automated development tests are separate and are not required to
run the report.
