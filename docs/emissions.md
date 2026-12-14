# IS whole-dwelling emissions scenarios

The emissions layer estimates direct CO2 mass per representative dwelling from
the existing PMF-derived carbon-stock results. It preserves the SF separation
between inventory inputs, emission parameters, species calculations, model
persistence and reporting. A small set of documented scenarios replaces the
SF event-category, fire-area and sigmoid calculations at this stage.

The inventory database remains at its existing schema version. No fire-event
database, new SQL tables, emission workbook ingestion or new path configuration
is required. There is no estimate of fire frequency or annual emissions. CO is
unestimated, rather than assigned a zero emission factor.

## Run the model and report

Run these commands from the project root with the usual virtual environment
active. The existing `dwelling_item_carbon_stock` and `dwelling_carbon_stock`
tables must contain current applied results.

1. Preview the emissions model. This reads the inventory database and prepares
   results in memory without writing a file:

   ```powershell
   python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions
   ```

2. Apply the model to register its literature references and save its generated
   result snapshot:

   ```powershell
   python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply
   ```

3. Write the combined workbook and figures, including emissions:

   ```powershell
   python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write
   ```

For an emissions-only report, use:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage emissions --write
```

The combined `all` stage now includes emissions, so its generated snapshot must
exist before running that stage. Existing individual inventory, carbon and fuel
report stages continue to work without an emissions snapshot. To write the
previous four-stage report explicitly:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory carbon_stock fuel_load fuel_load_density --write
```

If carbon results are missing or stale, rebuild the affected upstream stages
first. Where the current PMFs and resolved item properties are already valid,
the carbon build alone is sufficient:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type carbon_stock --apply
python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply
```

A full database rebuild or repeated ingestion is not needed solely to add the
emissions layer. `scripts.check_db_status` will continue to show the existing
SQL tables, including the expanded literature catalogue; calculated emissions
are saved in the generated file described below.

### Optional hypothetical event size

`--dwellings` supplies a positive integer number of affected representative
dwellings; the default is one. For example:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --dwellings 100 --apply
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write
```

This scales expected emissions into a separate hypothetical-event output. It
does not change any per-dwelling mean or item quartile. A settlement row uses
that settlement's representative dwelling; the pooled row uses the pooled
inventory. Each row is a separate scenario and must not be added to the other
settlements or to the pooled row. The supplied count is neither the survey
sample size nor an observed fire-event count.

Each applied run replaces the generated emissions snapshot for that database,
including its assumed dwelling count. To return to per-dwelling reporting only,
apply the model again without `--dwellings` (or with `--dwellings 1`).

## Calculation and parameter meanings

For each item, inventory scope, settlement and carbon origin:

```text
expected_CO2_kg = expected_carbon_kgC * b * p_CO2 * (44 / 12)
hypothetical_event_CO2_kg = expected_CO2_kg * affected_dwellings
```

| Term | Meaning |
|---|---|
| `expected_carbon_kgC` | Stored PMF-derived stock, including valid item-absence zeros |
| `b`, `combustion_completeness_factor` | Fraction of initial inventory carbon entering the assumed combustion carbon budget |
| `p_CO2`, `CO2_emission_factor` | Fraction of that participating carbon allocated to CO2 |
| `b * p_CO2` | Fraction of initial inventory carbon represented as CO2 carbon |
| `44 / 12` | Conversion from carbon mass in CO2 to full CO2 molecular mass |

Both factors are dimensionless fractions. Neither is a kg CO2/kg fuel yield.
Whole-dwelling involvement does not itself establish complete consumption or
complete oxidation. The separate factors make those assumptions visible.

The same scenario factors apply to total, fossil and biogenic carbon, retaining
their accounting identity. Total CO2 is the physical mass sum of fossil and
biogenic CO2. It is not CO2-equivalent and does not include other greenhouse
gases, replacement/embodied emissions, atmospheric chemistry or a claim that
biogenic emissions are climate neutral.

### Configured scenarios

The editable definitions are `DEFAULT_SCENARIOS` in
`scripts/fire/emission_parameters.py`:

| Scenario | Carbon participation `b` | CO2 allocation `p_CO2` | Effective initial-carbon fraction | kg CO2 per initial kgC |
|---|---:|---:|---:|---:|
| Lower | 0.40 | 0.87 | 0.348 | 1.2760 |
| Central | 0.80 | 0.95 | 0.760 | 2.7867 |
| Upper | 1.00 | 0.98 | 0.980 | 3.5933 |

These are **sensitivity scenarios**. The central case is an illustrative
reference case, not a measured mean IS fire. Lower and upper are not probable
bounds, quartiles, confidence limits or prediction intervals. Pairing both
lower assumptions and both upper assumptions provides a transparent range of
conditional model outcomes; it supplies no probability of those outcomes.
The upper case is also distinct from the complete-oxidation potential of
`carbon stock * 44 / 12`.

Keep the three configured names in `lower`, `central`, `upper` order and keep
their effective CO2 fractions ordered. Parameter validation rejects invalid
fractions, duplicate scenario names and misordered default effective factors.
After changing assumptions, rerun `fire_emissions --apply` before reporting.
The generated parameter records distinguish modified user assumptions from
the unchanged reference values and their cited basis.

## Sources and transfer assumptions

### CO2 allocation

The BHASMA supporting measurements report 21 direct combustion-efficiency
(CE) values with mean **0.9493548**, minimum **0.8710887** and maximum
**0.9787897**. The model rounds these to **0.95**, **0.87** and **0.98** as
provisional CO2 carbon-allocation surrogates. This transfers laboratory evidence
to the participating-carbon budget of a representative IS dwelling; it is an
explicit approximation, not an IS whole-fire calibration. The measured sample
range does not establish population bounds for IS fires. Source: BHASMA,
[DOI 10.1021/acs.est.5c04682](https://doi.org/10.1021/acs.est.5c04682),
supporting information, Tables S5/S6.

CE must not be confused with modified combustion efficiency (MCE), which
describes the CO2 share of the carbon represented by CO2 plus CO. A ratio
conditioned on those two gases does not specify all participating carbon or
the fraction of initial stock consumed. The implementation uses the directly
reported **CE** column for its provisional CO2 allocation.

Published supplementary fuel-mass emission factors and paired CE/MCE and
concentration fields did not reconcile under a single carbon-balance conversion
in this review. CO remains unestimated pending clarification. Published
measurements have not been silently corrected or clipped. The carbon remainder
cannot all be assigned to CO: it can include other gases, particles and residual
carbon. Accordingly, no CO result of zero is implied.

### Carbon participation

Holder et al. (2023) assume that **80% of the combustible mass of destroyed
structures is consumed**. The central `b = 0.8` uses this published modelling
precedent, adding the assumption that inventory carbon is consumed in the
same proportion as combustible mass. Selective combustion and char retention
can violate that approximation. It is not a measured mean consumption fraction
for this IS survey. Source:
[DOI 10.1093/pnasnexus/pgad186](https://doi.org/10.1093/pnasnexus/pgad186).

`b = 0.4` and `b = 1.0` retain the SF entire-dwelling sensitivity range. They are
scenario assumptions, not empirical lower and upper IS consumption bounds.

### Ventilation context and future refinement

Walls, Olivier and Eksteen's full-scale experiments found ventilation-controlled
fully developed fires even with the door open and construction gaps. Their
representative test also showed external flames and changing openings. Actual
timber-frame dwellings can collapse differently from the steel-framed test
enclosures. These observations support explicitly acknowledging changing
ventilation; they do not supply a CO2/CO factor or numerical consumption
fraction. See *Fire Safety Journal* 91 (2017), pp. 1004–1005,
[DOI 10.1016/j.firesaf.2017.03.061](https://doi.org/10.1016/j.firesaf.2017.03.061).

Walls and Zweig's overview similarly describes variable doors, windows, gaps
and cladding deformation and identifies its treatment as qualitative. See
*Advanced Technologies for Sustainable Systems*, pp. 97–98,
[DOI 10.1007/978-3-319-48725-0_10](https://doi.org/10.1007/978-3-319-48725-0_10).
The supplied filename calls this 2016; the chapter carries a 2017 publication
date.

Wall construction, openings, collapse and measured combustion behaviour could
inform later ventilation-specific scenarios. No wall-based factor, sigmoid or
fire-category allocation is implemented now. Multiple-dwelling involvement
alone does not establish uniformly well-ventilated combustion.

## Populations, statistics and plots

Emissions use the stored carbon results. They do not return to individual
survey responses or impose a complete-case sample across fixed inventory,
movable inventory and stored fuels. Those categories retain their independently
eligible samples. Pooled expectations retain the pooled PMF weighting.

Valid absence zeros remain in unconditional means. Missing or unresolved carbon
values remain undefined, and known zero contributions remain numerical zero.
Presence continues to mean **positive item quantity**, even if an item's fossil
or biogenic emissions contribution is zero.

Under each fixed scenario, item statistics scale by the same non-negative
factor as the carbon stock. The main item figures use the central scenario.
Total CO2 retains its own blue horizontal mean bar with a separate conditional
Q25–Q75 row and median marker. Biogenic and fossil CO2 share one figure per
inventory category: each item has four display rows, with the biogenic
mean/range above the fossil mean/range. Biogenic marks use dark/light green;
fossil marks use dark/light red. Item labels and occurrence/sample-size
annotations are shared across both origins. The combined plots use a compact
single-page layout. Those conditional quartiles describe item variation
among positive quantities. They do not describe uncertainty in the combustion
parameters. The lower/central/upper scenario means are shown separately in the
scenario table and comparison figure.

Category and whole-dwelling totals are expectations. Item quartiles are not
added to obtain aggregate quartiles. Scaling an expected value by a dwelling
count does not estimate a distribution or uncertainty interval for an actual
multi-dwelling fire.

## Citation catalogue

`EMISSION_LITERATURE` in `scripts/fire/emission_parameters.py` defines the same
bibliographic fields used by the inventory input workbooks. The emissions apply
step registers these two references in the existing `literature_sources` table:

| citation_key | Reference | URL |
|---|---|---|
| `RID2025` | Ridgway et al. (2025), BHASMA emissions study | https://doi.org/10.1021/acs.est.5c04682 |
| `HOL2023` | Holder et al. (2023), WUI fire emissions estimates | https://doi.org/10.1093/pnasnexus/pgad186 |

The existing `URL` field stores the canonical DOI link, retaining both the DOI
and its destination without a schema change. A dedicated `sources` record with
`data_source_type = emission_parameters` records the supplying Python module;
references are not incorrectly attributed to a vocabulary workbook. Successful
catalogue changes are recorded in `ingest_log`. Inventory inputs, PMFs and stored
carbon/fuel outputs are preserved.

Repeated application with identical reference records is a database no-op.
Matching catalogue records supplied elsewhere retain their provenance. A
conflicting key with a different externally supplied reference produces an
explicit error instead of overwriting it.

The report's `emissions_parameters` table contains one `Citation key` column.
The unchanged central scenario lists `RID2025, HOL2023`; lower and upper list
`RID2025`. Altering a factor removes its source attribution as before. Full
DOI/URL columns are omitted, and numerical summary sheets gain no citations.

## Generated snapshot and validation

Applying the model writes:

```text
<inventory database directory>/model_outputs/<database stem>_fire_emissions.json
```

For `pooled_inventory.sqlite`, the generated filename is
`pooled_inventory_fire_emissions.json`. The command prints its resolved path.
The JSON is an automatically generated **model output** containing parameters,
citation keys, provenance and calculated item/scope results. It is not a
test file, a workbook to ingest or an input to edit manually. It is required
when the report includes emissions and is recreated by the apply command.

Before calculation, the source carbon snapshot is checked for current input
signatures, complete row coverage, sample consistency, result statuses,
aggregate identities and carbon balance. Preview opens the database read-only.
Apply uses the existing cooperative lock and a transaction to register the
reference catalogue, then atomically publishes the prepared output file. If
file publication fails, the previous result file is preserved; the committed
reference records remain and the command can safely be repeated.

When reporting, the loader checks the generated result's integrity signature,
source carbon snapshot, current parameters, method version, result coverage and
the corresponding literature catalogue definitions.
A missing or stale result produces a rebuild instruction. Reporting does not
recalculate the emissions model or silently refresh its output. Rebuilding
carbon outputs, changing their labels or changing emissions assumptions can
require an emissions rebuild even if some displayed values happen to match.

## Report outputs

Emissions use green worksheet tabs and matching table-header fills (`70AD47`).
Their figures are kept in the report run's `emissions/` folder. Existing output
families retain their names, folders and colours. Emissions add nine worksheets
by default, giving 29 in the combined five-stage report. An optional event
worksheet raises the combined count to 30 when `--dwellings` is greater than one.

| Worksheet | Contents |
|---|---|
| `emissions_summary` | Central-scenario category and dwelling expectations, with separate category sample rows |
| `emissions_fixed` | Fixed-item central means by settlement, with total/fossil/biogenic sections |
| `emissions_movable` | Movable-item central means by settlement |
| `emissions_fuel` | Stored-fuel central means by settlement |
| `emissions_pooled` | Pooled item statistics under central parameters, plus lower/upper sensitivity means |
| `emissions_all_stats` | Equivalent item statistics for each settlement and pooled group |
| `emissions_scenarios` | Lower, central and upper expected values by scope and settlement |
| `emissions_parameters` | Parameters, source assumptions, citation keys and interpretation |
| `emissions_provenance` | Model method, build identifiers and source carbon provenance in a separate two-column layout |
| `emissions_event` | Optional hypothetical-event expected values when `--dwellings` is greater than one |

The emissions figures comprise three pooled total-CO2 item plots, three pooled
combined biogenic/fossil item plots, a central settlement summary, a pooled
inventory-type comparison and a separate scenario comparison: nine figures in
total. The pooled comparison has four rows: fixed combustibles, movable items,
stored fuels and total. Each row stacks the stored central biogenic and fossil
means in dark green and dark red, with its combined value labelled in blue.
Category sample sizes remain separate, including in the total row; no aggregate
quartiles are calculated. The estimates come directly from the pooled PMF-derived
results, without averaging settlement means or reprocessing survey records.

All separate total-CO2 figures use blue
shades, including the settlement and scenario summaries. The workbook's
emissions tabs and table-header fills remain green. The shared plotter exports PNG and PDF
versions. See [inventory_reporting.md](inventory_reporting.md) for the complete
workbook layout and reporting options.

## Module responsibilities

| Module | Responsibility |
|---|---|
| `scripts/fire/fire_model_io.py` | Read and validate the stored inventory carbon snapshot |
| `scripts/inventory/output_validation.py` | Shared stored-output checks used by modelling and reporting |
| `scripts/fire/emission_parameters.py` | Scenario definitions, parameter validation and source records |
| `scripts/fire/emission_literature.py` | Register and validate the code-defined references in the existing literature catalogue |
| `scripts/fire/emission_conversion_factors.py` | Carbon-to-molecular-mass conversion constants |
| `scripts/fire/fire_species_model.py` | Pure species calculations preserving carbon origins and statistic meanings |
| `scripts/fire/build_fire_emissions.py` | Preview/apply runner, provenance, generated snapshot and report-time checks |
| `scripts/fire/emission_report_outputs.py` | Arrange stored emissions in the existing report-table contract |
| `scripts/fire/model_report.py` | Stage selection and shared workbook/plot dispatch |

The installation package contains runtime code and documentation. Automated
`test_` scripts are optional development checks and are supplied separately;
they are not model dependencies.
