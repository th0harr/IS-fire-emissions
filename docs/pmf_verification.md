# IS inventory PMF implementation and verification

Verified against the supplied version 7 snapshot on 12 December 2026.

## Completed scope

The `inventory` modelling action now builds all four existing empirical item
and geometry PMF/summary tables. The implementation preserves the existing
schema, resolved quantities, category eligibility and partition inference.
Upstream invalidation is implemented, and all 18 regression tests pass.
The CLI preview, applied build and database-status commands also succeeded.

Dwelling carbon-stock aggregation, joint predictive distributions, event
predictions and detailed comparison with May's results remain subsequent
stages. No combustion or emissions calculation is performed by this update.

## Installing and running the update

The update ZIP contains complete modified/new files at their repository-relative
paths. Extract it into the current `IS-fire-emissions` repository, replacing
matching files. `config/local_paths.example.yaml` is the example template;
the working `config/local_paths.yaml`, source workbooks and database are not
included or replaced. The example now includes the existing `rules` ingest
path, matching the supplied working configuration.

The supplied database already has schema v7 and the required resolved inputs.
Run the following from the repository root with the existing Python environment
active; no database initialisation or repeated upstream resolution is needed
for this first build.

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type inventory
python -m scripts.model --profile tom --db IS_inventory_db --type inventory --apply
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

The first command performs a read-only preview and reports prepared row counts.
The second atomically replaces all four statistical tables. The third reports
all table counts, SQLite integrity and foreign-key violations.

`quick_run.md` was not present in the supplied archive, so this package provides
a new guide using preview/apply command pairs and one reusable database-check
section. The current resolved database starts at Stage 7 in that guide.

## Files and responsibilities

| File | Purpose |
|---|---|
| `scripts/inventory/build_inventory_distributions.py` | New empirical item and geometry builder |
| `scripts/inventory/statistical_outputs.py` | Shared deletion of the four derived statistical tables |
| `scripts/model.py` | Registers `--type inventory` with existing preview/apply behaviour |
| `scripts/inventory/dwelling.py` | Invalidates statistical and resolved outputs before survey replacement |
| `scripts/inventory/dwelling_resolution.py` | Extends dwelling invalidation to statistical outputs |
| `scripts/inventory/item_resolution.py` | Reuses dwelling/statistical invalidation before item replacement |
| `config/local_paths.example.yaml` | Includes the existing canonical `rules` route |
| `docs/model.md`, `docs/db_structure.md`, `docs/ingest.md` | Updated methods, table semantics and rebuild dependencies |
| `quick_run.md` | Ordered commands with one reusable database check |
| `tests/test_inventory_distributions.py`, `tests/__init__.py` | Reproducible regression checks using temporary database backups |
| `docs/pmf_verification.md` | This verification record |
| `verification/*.csv` | Review exports from the isolated applied build |

The existing initializer and numerical resolver scripts retain their supplied
contents. No new Python dependencies are required.

## Verified outputs

| Table | Rows after the applied build |
|---|---:|
| `item_quantity_pmf` | 4,671 |
| `item_quantity_summary` | 460 |
| `dwelling_geometry_pmf` | 2,431 |
| `dwelling_geometry_summary` | 40 |

There are 46 dictionary items and nine settlements. The 460 item summaries
therefore represent 46 items across nine settlement groups plus one pooled
group. The 40 geometry summaries represent four parameters over those same
ten groups. Pooled rows use `settlement_code IS NULL`.

All populated PMF groups sum to probability one within floating-point tolerance.
Their frequencies sum to their stored sample sizes. Pooled frequencies equal
the sums of settlement-specific frequencies. Rebuilding produces identical
outputs without duplicate pooled records.

### Eligible item populations

| Settlement | Surveyed dwellings | Fixed | Movable | Fuel |
|---|---:|---:|---:|---:|
| `block_6` | 75 | 55 | 65 | 66 |
| `bosasa` | 75 | 50 | 65 | 56 |
| `burundi` | 75 | 68 | 73 | 52 |
| `california` | 41 | 38 | 38 | 30 |
| `damasco` | 16 | 16 | 16 | 14 |
| `freedom_farm` | 99 | 83 | 83 | 76 |
| `mtshini_wam` | 13 | 9 | 13 | 7 |
| `phansti_kocingo` | 70 | 48 | 63 | 48 |
| `shukushukuma` | 78 | 61 | 77 | 65 |
| **Pooled** | **542** | **428** | **493** | **414** |

These are category base populations. The implementation can omit a particular
dwelling/item observation when a known contribution has a NULL quantity or an
explicit item-scope exclusion. Such an omission removes the complete item total
from its denominator, preserving other usable items. There are no additional
such item-level exclusions in this supplied snapshot, so every item in a
category currently shares its category denominator.

Whole-dwelling omission flags do not define these populations. In particular,
useful movable inventories remain available from dwellings with incomplete
geometry. Electricity-only dwellings can legitimately have no stored-fuel
contribution rows and still belong to the fuel population; absence of a fuel
row must not exclude them.

### Pooled geometry summaries

| Parameter | Unit | n | Mean bounds | Q25 bounds | Median bounds | Q75 bounds |
|---|---|---:|---:|---:|---:|---:|
| `area_floor_m2` | m2 | 433 | 20.748 | 11.800 | 17.960 | 25.240 |
| `partition_count` | count | 433 | 1.808–1.998 | 1.000 | 2.000 | 2.000 |
| `wall_ext_area_m2` | m2 | 430 | 41.037 | 30.104 | 38.180 | 47.700 |
| `wall_int_area_m2` | m2 | 433 | 30.890 | 17.300 | 28.979 | 39.172 |

Displayed values are rounded only for this report; the database and CSV outputs
retain their numerical precision. Exact areas have equal lower/upper bounds.
The partition mean interval arises from the unresolved three-or-four category;
it is not a confidence interval.

The partition distribution remains:

| Lower bound | Upper bound | Frequency |
|---:|---:|---:|
| 0 | 0 | 3 |
| 1 | 1 | 172 |
| 2 | 2 | 172 |
| 3 | 4 | 82 |
| 5 | 5 | 3 |
| 6 | 6 | 1 |

The 109 unknown partition observations remain outside that distribution. The
three known zero cases are retained, including `BL6-0425` despite its missing
external-wall geometry. Positive area observations remain usable independently
of fixed-category completeness. Internal-wall statistics include 430 positive
areas and the three known zeros.

### Pooled fuel summaries

All five fuel distributions use 414 eligible observations. Means include zeros
unless explicitly labelled as conditional on a positive quantity.

| Item | Unit | Positive observations | Occurrence | Mean | Mean if present | Maximum |
|---|---|---:|---:|---:|---:|---:|
| `fuel_candle` | item | 8 | 1.93% | 0.220 | 11.375 | 50 |
| `fuel_charcoal` | kg | 0 | 0.00% | 0.000 | NULL | 0 |
| `fuel_gas` | L | 36 | 8.70% | 2.614 | 30.056 | 218 |
| `fuel_paraffin` | L | 35 | 8.45% | 3.374 | 39.914 | 420 |
| `fuel_wood` | kg | 1 | 0.24% | 0.048 | 20.000 | 20 |

Every fuel has pooled Q25, median and Q75 equal to zero because positive
occurrence is below 25% for each item. Conditional means therefore provide
useful additional context. Charcoal's entire fitted distribution is at zero,
and its conditional mean/mode are NULL. Wood is present in one eligible
resolved inventory; it is not absent from the survey-derived fuel data.

High gas, paraffin and candle quantities remain unchanged. The existing
warnings are diagnostic: the PMF stage does not cap quantities, convert
suspected units or reinterpret them as expenditure. These survey quantities
are proxies for stored inventory, not measurements at an actual fire.

## Statistical conventions implemented

- Aggregate every valid role for an item within its dwelling before counting
  observations; retain the role-specific records underneath.
- Use all applicable dictionary items and the independent category eligibility
  flags. Preserve valid absence zeros and never-present items.
- Retain observed quantities as empirical support, without a fixed 0–10 range,
  bins, support rounding, smoothing or a fitted distribution.
- Detect explicit item-scope exclusions through all rule assignments, not just
  the principal rule or propagated omission flags. Do not retain a partial
  item total when a contribution is excluded or unquantified.
- Stop on an unidentified positive or unknown quantity in an eligible category;
  it cannot be allocated to an item or converted to a known absence.
- Calculate unconditional statistics over all valid observations; positive-only
  conditional statistics use their own denominator.
- Choose the smallest mode on ties. If several distinct positive values all
  occur once, the conditional mode is NULL. One positive support value remains
  its own conditional mode, even if seen only once.
- Select Q25, median and Q75 by inverse empirical CDF, without interpolation.
- For zero eligible observations, retain a summary with zero observation and
  positive-observation counts, NULL statistics and no PMF rows.
- Pool integer frequencies and eligible denominators. Do not average settlement
  probabilities or summary values.
- Keep `(3, 4)` as one ordered partition category. Its mean, mode, quantiles
  and maximum retain the appropriate bounds.

## Invalidation and transactions

| Upstream action applied | Outputs cleared | Required subsequent build |
|---|---|---|
| Vocabulary or item-rule replacement | Item properties, resolved dwellings, all four statistical tables | `resolve_items` → `resolve_dwellings` → `inventory` |
| Survey or dwelling-rule replacement | Resolved dwellings and all four statistical tables | `resolve_dwellings` → `inventory` |
| Item resolver rerun | Resolved dwellings and all four statistical tables, while replacing item properties | `resolve_dwellings` → `inventory` |
| Dwelling resolver rerun | All four statistical tables, while replacing resolved dwellings | `inventory` |

Pooled rows are explicitly cleared. Unchanged input files skipped by ingestion
remain a no-op. Preview preserves live outputs. The existing caller owns the
lock and transaction, so a failed replacement restores the previous inputs
and derived results together. Warning history is preserved; the PMF builder
itself appends no warnings.

## Verification performed

All 18 tests in `tests.test_inventory_distributions` passed on temporary SQLite
backups of the supplied snapshot. Coverage includes the following:

1. Snapshot sample sizes, probability normalisation, frequency totals and
   independently calculated quantity means.
2. Weighted pooled frequencies for item and geometry distributions.
3. Never-present items, valid absence zeros and empty populations.
4. Within-dwelling role aggregation, continuous quantities and values above 10.
5. Inverse CDF quantiles, conditional unique-value modes and tie handling.
6. Independent geometry populations, valid zeros and ambiguous partition bounds.
7. Named missing quantities and explicit item-scope exclusions without invented
   absences or partial totals; unidentified positive items fail clearly.
8. Byte-for-byte unchanged preview, identical repeat builds, cooperative locks
   and atomic rollback after an injected INSERT failure.
9. Both upstream resolvers and all four workbook ingestion paths invalidate
   statistical outputs, with rollback restoring the previous snapshot.

The CLI was also exercised through an isolated path configuration using the
same `tom` profile and `IS_inventory_db` handle: preview, apply and
`check_db_status` all returned exit code zero. SQLite integrity was `ok`, with
zero foreign-key violations. All 24 non-statistical tables were compared
row-for-row with the source and remained unchanged after the PMF build.
The supplied source database's SHA-256 remained unchanged.

Validation runtime: Python 3.12.16. The checks ran on isolated
copies here; they did not execute against the user's Windows database.

### Reproducing the regression suite

The tests deliberately use the known 542-dwelling snapshot counts. They are
regression checks for this dataset, not fixed expectations for a future survey.
Set `IS_TEST_DB` to the supplied/current matching snapshot. For the configured
local database, PowerShell can obtain its path directly:

```powershell
$env:IS_TEST_DB = python -c "from pathlib import Path; from scripts.path_config import load_local_paths_config, resolve_db_path; print(resolve_db_path('tom', 'IS_inventory_db', load_local_paths_config(Path('config/local_paths.yaml'))).db_path)"
python -m unittest tests.test_inventory_distributions -v
```

The suite reads that database and makes temporary backups for all mutations.
It locates workbooks beside the fixture, in the repository or in the normal
`config/vocab` and `raw/surveys` directories under the database root. If a
required workbook is unavailable, that workbook verification is explicitly
skipped; `IS_TEST_INPUT_DIR` can point to a directory holding the four inputs.

## Using the CSV exports and database results

The `verification` directory contains the four full statistical tables and
`eligible_observations.csv`. Blank `settlement_code` cells represent pooled
rows. Blank statistic cells represent SQL NULL; numerical zero is written as
zero. These are review exports from the isolated build, not input files to
ingest. The local `inventory --apply` command creates the authoritative
statistical tables in the configured database.

For example, inspect all pooled item summaries in SQLiteStudio:

```sql
SELECT item_category, item_name, reference_unit,
       n_observations, n_present, occurrence_probability,
       quantity_mean, quantity_mean_if_present,
       quantity_mode, quantity_mode_if_present,
       quantity_q25, quantity_median, quantity_q75, quantity_max
FROM item_quantity_summary
WHERE settlement_code IS NULL
ORDER BY item_category, item_name;
```

For a particular settlement, replace the WHERE clause with, for example,
`WHERE settlement_code = 'block_6'`. Both sets of outputs are created by the
same build. Role-specific and fuel-use-specific interrogation remains possible
through `dwelling_inventory_resolved`, joined to `dwelling_resolved`.

## Interpretation for the next modelling stage

The empirical distributions describe the mix of eligible surveyed dwellings;
they are not automatically population-representative estimates. Category
missingness varies by settlement. Recorded zeros follow the agreed resolution
conventions and cannot all be described as independently confirmed absences.

Marginal item PMFs do not retain co-occurrence. The linked dwelling records are
preserved for later joint distributions. Item means can be combined with an
appropriate population interpretation, but summing item quartiles does not
give dwelling-total quartiles. Q25–Q75 describes empirical variation rather
than a confidence interval for the mean. Multiplying per-dwelling quartiles
by a dwelling count gives scenarios, not generally quantiles of a sum.

The statistical foundation is ready for the subsequent carbon-stock and
predictive-distribution design. That stage must retain separate fixed,
movable and fuel contributions, as well as fossil and biogenic carbon.
