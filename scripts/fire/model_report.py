"""Read-only reporting for the Informal Settlements model.

Retain the Scottish Fire reporting structure: this module reads and summarises
SQLite results, ``fire_report_output`` writes the workbook, and
``fire_report_plots`` draws figures. All three consume the same ReportTable
objects. Stored carbon-stock, fuel-load and density results use the same writer
and plotter through ``inventory_report_outputs``. The emissions adapter reads a
generated model snapshot and adds its tables to this same report. It never
recalculates emissions or modifies the inventory database.

Inventory means include valid absence zeros. Conditional quartiles describe
positive quantities only and use the PMF builder's inverse empirical CDF.
Neither these additional statistics nor any presentation choices change the
stored item-occurrence PMFs. Quantities retain their dictionary reference units.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
from pathlib import Path
import sqlite3
from typing import Any, Iterable, Optional, Sequence

from scripts.path_config import load_local_paths_config, resolve_db_path
from scripts.inventory.build_inventory_distributions import (
    ELIGIBILITY_FIELDS, GEOMETRY_UNITS, inverse_cdf,
)
from scripts.fire.fire_report_output import (
    create_report_run_directory, write_report_workbook,
)
from scripts.fire.fire_report_plots import create_report_plots


# Keep stage selection and output conventions consistent with the SF report.
# Add later stages here when their corresponding model outputs are implemented.
STAGE_ORDER = ("inventory", "carbon_stock", "fuel_load", "fuel_load_density", "emissions")
DEFAULT_STAGES = ("inventory",)
OUTPUT_ROOT = Path("outputs")
MAX_CONSOLE_ROWS = 50
CATEGORY_LABELS = {
    "item_fixed": "Fixed inventory",
    "item_movable": "Movable inventory",
    "item_fuel": "Stored fuels",
}
GEOMETRY_LABELS = {
    "area_floor_m2": "Floor area",
    "wall_ext_area_m2": "External wall area",
    "wall_int_area_m2": "Internal wall area",
    "partition_count": "Internal partitions",
}
STATISTIC_CONVENTION = (
    "Means include valid zero quantities. Conditional quartiles use only "
    "positive quantities, weighted by PMF frequencies: the smallest observed "
    "quantity whose cumulative frequency reaches p times n_present."
)
ELIGIBILITY_NOTE = (
    "Fixed, movable and fuel inventories use their own category eligibility. "
    "An unknown or excluded item quantity is not an absence zero; its actual "
    "denominator is retained in the detailed statistics."
)
POOLED_WEIGHTING = (
    "All eligible observations are pooled across settlements. Settlement "
    "means and probabilities are not averaged with equal settlement weights."
)
REBUILD_HINT = (
    "Run the inventory modelling stage (--type inventory --apply) with the "
    "same profile and database, then rerun this report."
)


@dataclass
class ReportTable:
    """One report-ready table, retaining the SF presentation contract."""

    stage: str
    name: str
    title: str
    rows: list[dict[str, Any]]
    columns: list[str]
    applied_groupings: list[str] = field(default_factory=list)
    skipped_groupings: list[str] = field(default_factory=list)
    summary_lines: list[str] = field(default_factory=list)
    incident_count: Optional[int] = None
    incident_count_label: str = "Modelled fire events"
    plot_value_column: Optional[str] = None
    plot_lower_column: Optional[str] = None
    plot_upper_column: Optional[str] = None
    plot_value_label: Optional[str] = None
    plot_category_columns: list[str] = field(default_factory=list)
    plot_series_column: Optional[str] = None
    description: Optional[str] = None
    console_column_max_widths: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    # Presentation extensions: database keys remain unchanged in rows.
    column_labels: dict[str, str] = field(default_factory=dict)
    worksheet_name: Optional[str] = None
    cell_notes: dict[tuple[int, str], str] = field(default_factory=dict)
    output_type: Optional[str] = None
    plot_settings: dict[str, Any] = field(default_factory=dict)
    filterable: bool = False


@dataclass
class ReportResult:
    """Complete result returned by the reporting aggregation layer."""

    db_path: Path
    requested_stages: list[str]
    requested_groupings: list[str]
    hide_ranges: bool
    units: list[str]
    metadata: dict[str, Any]
    event_summary: dict[str, Optional[int]]
    tables: list[ReportTable]


# =============================================================================
# SQLITE AND STATISTICAL HELPERS
# =============================================================================

def _connect_read_only(db_path: Path) -> sqlite3.Connection:
    """Open SQLite in read-only mode; missing files are never created."""
    conn = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _fetch_dicts(conn: sqlite3.Connection, sql: str, parameters=()) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute(sql, parameters)]


def _require_columns(conn: sqlite3.Connection, table: str, columns: Iterable[str]) -> None:
    # Identifiers here are controlled constants, never user-supplied SQL.
    found = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
    missing = set(columns) - found
    if missing:
        raise ValueError(
            f"Required inventory table/columns missing: {table}: "
            f"{', '.join(sorted(missing))}. {REBUILD_HINT}"
        )


def _weighted_quantile(
    values_and_frequencies: Iterable[tuple[float, int]], probability: float,
) -> Optional[float]:
    """Use the existing PMF builder's inverse CDF, without interpolation."""
    if not math.isfinite(probability) or not 0 <= probability <= 1:
        raise ValueError("Quantile probability must be between zero and one.")
    frequencies: Counter = Counter()
    for value, frequency in values_and_frequencies:
        if value is None or not math.isfinite(float(value)) or float(value) < 0:
            raise ValueError("PMF quantities must be finite and non-negative.")
        if frequency is None or not math.isfinite(float(frequency)) or int(frequency) != frequency or frequency < 0:
            raise ValueError("PMF frequencies must be non-negative integers.")
        if frequency:
            frequencies[float(value)] += int(frequency)
    return float(inverse_cdf(frequencies, probability)) if frequencies else None


def _conditional_quantity_statistics(pmf_rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Positive-only statistics; absence has no conditional quartile values."""
    positive = [
        (row["quantity_value"], row["item_frequency"])
        for row in pmf_rows if row["quantity_value"] > 0
    ]
    return {
        "n_present": sum(frequency for _, frequency in positive),
        **{
            f"quantity_{name}_if_present": _weighted_quantile(positive, probability)
            for name, probability in (("q25", 0.25), ("median", 0.5), ("q75", 0.75))
        },
    }


def _item_key(row: dict[str, Any]) -> tuple:
    return tuple(row[key] for key in (
        "settlement_code", "item_category", "item_name", "reference_unit",
    ))


def _check_item_distribution(summary: dict[str, Any], pmf_rows: list[dict[str, Any]]) -> None:
    """Catch empty/stale or inconsistent statistical tables before plotting."""
    where = f"{summary['settlement_code'] or 'All settlements'} / {summary['item_name']}"
    frequencies: Counter = Counter()
    n = summary["n_observations"]
    if n is None or int(n) != n or n < 0:
        raise ValueError(f"Invalid sample size for {where}.")
    for row in pmf_rows:
        q, f = row["quantity_value"], row["item_frequency"]
        if q is None or not math.isfinite(q) or q < 0 or f is None or int(f) != f or f <= 0:
            raise ValueError(f"Invalid PMF support/frequency for {where}.")
        if q in frequencies or row["n_observations"] != n:
            raise ValueError(f"Duplicate PMF support or inconsistent sample size for {where}.")
        if not n or row["item_probability"] is None or not math.isclose(
            row["item_probability"], f / n, rel_tol=1e-9, abs_tol=1e-12,
        ):
            raise ValueError(f"Inconsistent PMF probability for {where}.")
        frequencies[q] = int(f)
    if sum(frequencies.values()) != n:
        raise ValueError(f"PMF/summary sample sizes disagree for {where}. {REBUILD_HINT}")
    present = sum(f for q, f in frequencies.items() if q > 0)
    if present != summary["n_present"]:
        raise ValueError(f"PMF/summary positive sample sizes disagree for {where}.")
    total = math.fsum(q * f for q, f in frequencies.items())
    expected = {
        "quantity_mean": total / n if n else None,
        "quantity_mean_if_present": total / present if present else None,
        "occurrence_probability": present / n if n else None,
    }
    for key, value in expected.items():
        actual = summary[key]
        if (value is None and actual is not None) or (
            value is not None and (actual is None or not math.isclose(actual, value, rel_tol=1e-9, abs_tol=1e-12))
        ):
            raise ValueError(f"PMF/summary {key} disagrees for {where}. {REBUILD_HINT}")


def _normalise_stages(values: Sequence[str]) -> list[str]:
    unknown = set(values) - {*STAGE_ORDER, "all"}
    if unknown:
        raise ValueError(f"Report stages not yet implemented: {', '.join(sorted(unknown))}.")
    return [stage for stage in STAGE_ORDER if stage in values or "all" in values]


# =============================================================================
# INVENTORY TABLE BUILDERS
# =============================================================================

ITEM_COLUMN_LABELS = {
    "settlement_label": "Settlement",
    "settlement_code": "Settlement code",
    "category_label": "Inventory category",
    "item_name": "Item code",
    "item_label": "Item",
    "reference_unit": "Unit",
    "n_observations": "Eligible observations (n)",
    "n_present": "Positive observations (n+)",
    "occurrence_probability": "Occurrence (%)",
    "quantity_mean": "Mean (all eligible)",
    "quantity_mean_if_present": "Mean (positive only)",
    "quantity_q25_if_present": "Q25 (positive only)",
    "quantity_median_if_present": "Median (positive only)",
    "quantity_q75_if_present": "Q75 (positive only)",
    "quantity_max": "Maximum observed",
    "quantity_q25": "Q25 (all eligible)",
    "quantity_median": "Median (all eligible)",
    "quantity_q75": "Q75 (all eligible)",
    "quantity_mode": "Mode (all eligible)",
    "quantity_mode_if_present": "Mode (positive only)",
}
ITEM_DETAIL_COLUMNS = [
    "category_label", "item_name", "item_label", "reference_unit",
    "n_observations", "n_present", "occurrence_probability", "quantity_mean",
    "quantity_q25_if_present", "quantity_median_if_present", "quantity_q75_if_present",
    "quantity_mean_if_present", "quantity_max", "quantity_q25", "quantity_median",
    "quantity_q75", "quantity_mode", "quantity_mode_if_present",
]


def _build_inventory_tables(conn: sqlite3.Connection) -> tuple[list[ReportTable], dict[str, Any]]:
    requirements = {
        "settlements": {"settlement_code", "settlement_name"},
        "item_dictionary": {"item_name", "item_description", "type", "reference_unit"},
        "dwelling_observations": {"dwelling_id"},
        "dwelling_resolved": {"settlement_code", *ELIGIBILITY_FIELDS.values()},
        "item_quantity_pmf": {
            "settlement_code", "item_category", "item_name", "reference_unit",
            "quantity_value", "item_frequency", "item_probability", "n_observations",
        },
        "item_quantity_summary": {
            "settlement_code", "item_category", "item_name", "reference_unit",
            "n_observations", "n_present", "occurrence_probability", "quantity_mean",
            "quantity_mean_if_present", "quantity_mode", "quantity_mode_if_present",
            "quantity_q25", "quantity_median", "quantity_q75", "quantity_max",
        },
        "dwelling_geometry_summary": {
            "settlement_code", "geometry_parameter", "reference_unit", "n_observations",
            *{f"value_{stat}_{bound}" for stat in ("mean", "mode", "q25", "median", "q75", "max")
              for bound in ("min", "max")},
        },
    }
    for table, columns in requirements.items():
        _require_columns(conn, table, columns)
    settlements = _fetch_dicts(conn, "SELECT * FROM settlements ORDER BY settlement_code")
    settlement_labels = {row["settlement_code"]: row["settlement_name"] for row in settlements}
    items = _fetch_dicts(conn, "SELECT item_name, item_description, type AS item_category, "
                        "reference_unit FROM item_dictionary ORDER BY type, item_name")
    dictionary = {row["item_name"]: row for row in items}
    summaries = _fetch_dicts(conn, "SELECT * FROM item_quantity_summary "
                            "ORDER BY settlement_code, item_category, item_name")
    if not summaries:
        raise ValueError(f"No item quantity summaries are available. {REBUILD_HINT}")
    pmf_by_item: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for row in _fetch_dicts(conn, "SELECT * FROM item_quantity_pmf"):
        pmf_by_item[_item_key(row)].append(row)

    # Category populations are displayed once beneath each comparison header.
    eligible = {(None, category): 0 for category in CATEGORY_LABELS}
    for settlement in settlement_labels:
        eligible.update({(settlement, category): 0 for category in CATEGORY_LABELS})
    eligibility_sql = ", ".join(
        f"SUM(CASE WHEN {column}=1 THEN 1 ELSE 0 END) AS {category}"
        for category, column in ELIGIBILITY_FIELDS.items()
    )
    for row in _fetch_dicts(conn, f"SELECT settlement_code, {eligibility_sql} "
                           "FROM dwelling_resolved GROUP BY settlement_code"):
        if row["settlement_code"] not in settlement_labels:
            raise ValueError("A resolved dwelling has an undefined settlement.")
        for category in CATEGORY_LABELS:
            eligible[row["settlement_code"], category] = int(row[category])
            eligible[None, category] += int(row[category])

    by_item = {}
    for row in summaries:
        key = _item_key(row)
        item = dictionary.get(row["item_name"])
        if (key in by_item or item is None or row["item_category"] not in CATEGORY_LABELS
            or item["item_category"] != row["item_category"]
            or item["reference_unit"] != row["reference_unit"]
            or (row["settlement_code"] is not None and row["settlement_code"] not in settlement_labels)):
            raise ValueError("Inventory summaries disagree with the current item/settlement dictionary. " + REBUILD_HINT)
        _check_item_distribution(row, pmf_by_item.get(key, []))
        if row["n_observations"] > eligible[row["settlement_code"], row["item_category"]]:
            raise ValueError("An item sample exceeds its current eligible category population. " + REBUILD_HINT)
        row.update(_conditional_quantity_statistics(pmf_by_item.get(key, [])))
        row["item_label"] = item["item_description"] or row["item_name"].replace("_", " ")
        row["category_label"] = CATEGORY_LABELS[row["item_category"]]
        row["settlement_label"] = ("All settlements" if row["settlement_code"] is None
                                   else settlement_labels[row["settlement_code"]])
        by_item[key] = row
    expected_keys = {
        (settlement, item["item_category"], item["item_name"], item["reference_unit"])
        for settlement in [None, *settlement_labels] for item in items
    }
    if set(by_item) != expected_keys or set(pmf_by_item) - expected_keys:
        raise ValueError("Inventory statistical tables have incomplete item/settlement coverage. " + REBUILD_HINT)

    # Pooled rows are stored once using SQL NULL. Check the disjoint settlement
    # frequencies, never concatenate pooled observations with settlement rows.
    for item in items:
        tail = (item["item_category"], item["item_name"], item["reference_unit"])
        pooled = Counter({r["quantity_value"]: r["item_frequency"] for r in pmf_by_item.get((None, *tail), [])})
        combined: Counter = Counter()
        for settlement in settlement_labels:
            combined.update({r["quantity_value"]: r["item_frequency"] for r in pmf_by_item.get((settlement, *tail), [])})
        if pooled != combined:
            raise ValueError(f"Pooled PMF does not match settlement observations for {item['item_name']}. {REBUILD_HINT}")

    pooled_rows = [row for row in summaries if row["settlement_code"] is None]
    tables: list[ReportTable] = []
    for category, title in CATEGORY_LABELS.items():
        n_row = {"_row_type": "sample_size", "item_label": "Eligible sample size (n)",
                 "reference_unit": "", "pooled": eligible[None, category],
                 **{s: eligible[s, category] for s in settlement_labels}}
        mean_rows = [n_row]
        cell_notes = {}
        exceptions = 0
        for pooled in (row for row in pooled_rows if row["item_category"] == category):
            row = {"item_label": pooled["item_label"], "reference_unit": pooled["reference_unit"]}
            for settlement, column in [(None, "pooled"), *[(s, s) for s in settlement_labels]]:
                detail = by_item[settlement, category, pooled["item_name"], pooled["reference_unit"]]
                row[column] = detail["quantity_mean"]
                cell_notes[len(mean_rows), column] = (
                    f"Item: {pooled['item_name']}\nEligible item observations: {detail['n_observations']}\n"
                    f"Positive observations: {detail['n_present']}"
                )
                exceptions += int(detail["n_observations"] != eligible[settlement, category])
            mean_rows.append(row)
        summary_lines = [
            "The n row gives category eligibility. Every mean includes valid absence zeros.",
            "Item-specific n and positive counts are in cell comments and item_all_stats.",
        ]
        if exceptions:
            summary_lines.append(f"{exceptions} mean cells use fewer observations than the category n row (unknown/excluded quantities).")
        tables.append(ReportTable(
            stage="inventory", name=f"inventory_{category.removeprefix('item_')}_mean",
            title=f"{title}: mean quantity per eligible dwelling", rows=mean_rows,
            columns=["item_label", "reference_unit", "pooled", *settlement_labels],
            applied_groupings=["settlement"], worksheet_name=category,
            description="Quantities retain their reference units; the pooled column combines eligible observations.",
            summary_lines=summary_lines, cell_notes=cell_notes,
            column_labels={"item_label": "Item", "reference_unit": "Unit", "pooled": "All settlements", **settlement_labels},
        ))

    details_description = (
        "Unconditional means and quartiles include valid zeros. Positive-only statistics describe "
        "dwellings with quantity > 0. Occurrence is n+ / n. Blank statistics mean not defined."
    )
    tables.append(ReportTable(
        stage="inventory", name="inventory_item_summary", title="Pooled inventory statistics",
        rows=pooled_rows, columns=ITEM_DETAIL_COLUMNS, worksheet_name="item_pooled",
        description=details_description, summary_lines=[POOLED_WEIGHTING, STATISTIC_CONVENTION],
        column_labels=ITEM_COLUMN_LABELS, plot_value_column="quantity_mean",
        plot_lower_column="quantity_q25_if_present", plot_upper_column="quantity_q75_if_present",
        plot_value_label="Mean quantity per eligible dwelling", plot_category_columns=["item_category", "item_name"],
        notes=["Conditional intervals are descriptive quartiles, not uncertainty in the mean.",
               "Positive-only modes are blank when distinct positive quantities are all unique (existing PMF convention)."],
    ))
    tables.append(ReportTable(
        stage="inventory", name="inventory_item_statistics", title="Item statistics by settlement and pooled",
        rows=summaries, columns=["settlement_label", "settlement_code", *ITEM_DETAIL_COLUMNS],
        worksheet_name="item_all_stats", description=details_description,
        summary_lines=["Pooled rows use a blank database settlement_code and the label All settlements.",
                       "This audit table contains both scopes; do not sum pooled and individual-settlement rows together."],
        column_labels=ITEM_COLUMN_LABELS, applied_groupings=["settlement"],
    ))
    tables.append(_build_inventory_dwelling_table(conn))
    metadata = {
        "model_name": "Informal Settlements inventory", "input_type": "IS survey",
        "schema_version": conn.execute("PRAGMA user_version").fetchone()[0],
        "surveyed_dwellings": conn.execute("SELECT COUNT(*) FROM dwelling_observations").fetchone()[0],
        "resolved_dwellings": conn.execute("SELECT COUNT(*) FROM dwelling_resolved").fetchone()[0],
        "settlement_count": len(settlements), "inventory_item_count": len(items),
        "statistic_convention": STATISTIC_CONVENTION, "pooled_weighting": POOLED_WEIGHTING,
        "eligibility_note": ELIGIBILITY_NOTE,
        "source_tables": "item_quantity_pmf; item_quantity_summary; dwelling_geometry_summary; dwelling_resolved; item_dictionary; settlements",
        "eligible_fixed": eligible[None, "item_fixed"], "eligible_movable": eligible[None, "item_movable"],
        "eligible_fuel": eligible[None, "item_fuel"],
        "blank_values": "No eligible observations: mean blank. No positives: positive-only statistics blank. A valid zero remains zero.",
        "geometry_note": "Geometry uses parameter-specific samples. Partition categories retain their recorded lower/upper bounds; no midpoint is imputed.",
        "validation": "PMF frequencies, probabilities, means, positive counts and pooled/settlement agreement checked in read-only mode.",
    }
    return tables, metadata


def _build_inventory_dwelling_table(conn: sqlite3.Connection) -> ReportTable:
    rows = _fetch_dicts(conn, "SELECT * FROM dwelling_geometry_summary WHERE settlement_code IS NULL")
    if len(rows) != len(GEOMETRY_UNITS) or {r["geometry_parameter"] for r in rows} != set(GEOMETRY_UNITS):
        raise ValueError("Pooled geometry summaries are missing or incomplete. " + REBUILD_HINT)
    rows.sort(key=lambda r: list(GEOMETRY_UNITS).index(r["geometry_parameter"]))
    for row in rows:
        row["geometry_label"] = GEOMETRY_LABELS[row["geometry_parameter"]]
    columns = ["geometry_label", "reference_unit", "n_observations"]
    labels = {"geometry_label": "Geometry parameter", "reference_unit": "Unit", "n_observations": "Eligible observations (n)"}
    for stat in ("mean", "q25", "median", "q75", "max", "mode"):
        for bound in ("min", "max"):
            key = f"value_{stat}_{bound}"
            columns.append(key)
            labels[key] = f"{stat.capitalize()} ({'lower' if bound == 'min' else 'upper'} bound)"
    return ReportTable(
        stage="inventory", name="inventory_dwelling_summary", title="Pooled dwelling geometry",
        rows=rows, columns=columns, worksheet_name="Dwelling geometry", column_labels=labels,
        description="Each parameter uses its own eligible observations. Exact measurements have equal lower and upper bounds.",
        summary_lines=["Partition categories such as 3-4 retain both recorded bounds; no midpoint or split probability is introduced.",
                       "These bounds describe the recorded geometry categories, not confidence intervals."],
    )


def _merge_report_metadata(current: dict, additional: dict) -> dict:
    """Retain provenance and validation from every selected output stage."""
    merged = {**current, **additional}
    sources = [current.get("source_tables", ""), additional.get("source_tables", "")]
    merged["source_tables"] = "; ".join(dict.fromkeys(
        table.strip() for source in sources for table in source.split(";") if table.strip()
    ))
    provenance = [*current.get("output_provenance", []), *additional.get("output_provenance", [])]
    unique = {}
    for record in provenance:
        key = (record.get("output_type"), record.get("build_id"), record.get("input_signature"))
        unique[key] = record
    merged["output_provenance"] = list(unique.values())
    merged["output_statuses"] = {**current.get("output_statuses", {}), **additional.get("output_statuses", {})}
    validations = [current.get("validation"), additional.get("validation")]
    merged["validation"] = " ".join(dict.fromkeys(value for value in validations if value))
    return merged


def build_model_report(
    db_path: str | Path, *, stages: Sequence[str] = DEFAULT_STAGES,
    group_by: Sequence[str] = ("none",), hide_ranges: bool = False,
    units: Sequence[str] = ("default",),
) -> ReportResult:
    """Read selected inventory tables and, if requested, the emissions snapshot.

    The SF argument names remain available to callers. Inventory has native
    units and fixed pooled/settlement views; unsupported overrides are rejected.
    """
    requested = _normalise_stages(stages)
    if not requested:
        raise ValueError("Select at least one available report stage.")
    if any(g != "none" for g in group_by) or hide_ranges or tuple(units) not in (("default",), ("native",)):
        raise ValueError("Inventory reports use native units, pooled/settlement summaries and the full descriptive statistics.")
    db_path = Path(db_path).resolve()
    with closing(_connect_read_only(db_path)) as conn:
        # A consistent snapshot also prevents a report from mixing tables from
        # different model builds if another connection starts a transaction.
        conn.execute("BEGIN")
        tables, metadata = [], {}
        if "inventory" in requested:
            inventory_tables, metadata = _build_inventory_tables(conn)
            tables.extend(inventory_tables)
        if any(stage in ("carbon_stock", "fuel_load", "fuel_load_density") for stage in requested):
            from scripts.fire.inventory_report_outputs import build_calculated_report_tables

            calculated_tables, calculated_metadata = build_calculated_report_tables(conn, requested, ReportTable)
            metadata = _merge_report_metadata(metadata, calculated_metadata)
            tables.extend(calculated_tables)
        if "emissions" in requested:
            from scripts.fire.build_fire_emissions import load_fire_emissions
            from scripts.fire.emission_report_outputs import build_emission_report_tables

            emissions_result = load_fire_emissions(conn, db_path)
            emissions_tables, emissions_metadata = build_emission_report_tables(emissions_result, ReportTable)
            metadata = _merge_report_metadata(metadata, emissions_metadata)
            tables.extend(emissions_tables)
        metadata.setdefault("eligibility_note", ELIGIBILITY_NOTE)
        metadata.setdefault("pooled_weighting", POOLED_WEIGHTING)
        metadata.setdefault("statistic_convention", STATISTIC_CONVENTION)
        metadata["report_stages"] = requested
        metadata["model_name"] = "Informal Settlements model report"
    stage_units = {
        "inventory": "item quantities: native units", "carbon_stock": "carbon stock: kgC",
        "fuel_load": "fuel load: MJ", "fuel_load_density": "fuel-load density: MJ/m² (area: m²)",
        "emissions": "direct CO2 emissions: kg CO2 per dwelling; stated sensitivity scenarios",
    }
    return ReportResult(
        db_path=db_path, requested_stages=requested, requested_groupings=[],
        hide_ranges=False, units=[stage_units[stage] for stage in requested], metadata=metadata,
        event_summary={}, tables=tables,
    )


# =============================================================================
# TERMINAL PRESENTATION AND CLI (SF CONVENTIONS)
# =============================================================================

def _format_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def _print_report_table(table: ReportTable) -> None:
    print("\n\n" + table.title)
    print("-" * len(table.title))
    if table.description:
        print(table.description)
    for line in table.summary_lines:
        print(line)
    # The complete statistics remain in the workbook; keep the terminal useful
    # as a compact inventory check instead of printing 460 wide audit rows.
    if table.name.endswith("_item_statistics"):
        print(f"{len(table.rows):,} detailed rows available in the Excel workbook.")
        return
    columns = table.columns
    if table.name == "inventory_item_summary":
        columns = ["item_label", "reference_unit", "n_observations", "n_present", "occurrence_probability",
                   "quantity_mean", "quantity_q25_if_present", "quantity_median_if_present", "quantity_q75_if_present"]
    elif table.name.endswith("_item_summary"):
        print(f"{len(table.rows):,} pooled item rows, including full descriptive statistics, are available in the Excel workbook.")
        columns = ["item_label", "n_observations", "n_present",
                   *[metric["mean"] for metric in table.plot_settings.get("metrics", [])]]
    labels = {**table.column_labels, "n_observations": "n", "n_present": "n+", "occurrence_probability": "Present (%)",
              "quantity_mean": "Mean", "quantity_q25_if_present": "Q25 (+)",
              "quantity_median_if_present": "Median (+)", "quantity_q75_if_present": "Q75 (+)"}
    displayed = table.rows[:MAX_CONSOLE_ROWS]

    def formatted(row, key):
        value = row.get(key)
        return f"{100 * value:.3g}" if key == "occurrence_probability" and value is not None else _format_value(value)

    widths = {key: min(max([len(labels.get(key, key)), *[len(formatted(row, key)) for row in displayed]]),
                       table.console_column_max_widths.get(key, 34)) for key in columns}

    def line(values):
        return " | ".join((value if len(value) <= widths[key] else value[:widths[key] - 3] + "...").ljust(widths[key])
                          for key, value in zip(columns, values))

    print()
    print(line([labels.get(key, key) for key in columns]))
    print("-+-".join("-" * widths[key] for key in columns))
    for row in displayed:
        print(line([formatted(row, key) for key in columns]))
    if len(table.rows) > len(displayed):
        print(f"... terminal display limited to {len(displayed)} of {len(table.rows)} rows.")


def print_report(result: ReportResult) -> None:
    print("\nInformal Settlements model report")
    print(f"Surveyed dwellings: {result.metadata['surveyed_dwellings']:,}; settlements: {result.metadata['settlement_count']:,}")
    print(ELIGIBILITY_NOTE)
    for table in result.tables:
        _print_report_table(table)


def _normalise_write_values(values: Optional[Sequence[str]]) -> set[str]:
    """Absent -> terminal only; --write -> workbook plus plot files, as in SF."""
    if values is None:
        return set()
    return {"tables", "plots"} if not values or "all" in values else set(values)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="model_report", description="Report IS inventory PMFs, stored dwelling outputs and generated emissions scenarios without changing the database.")
    parser.add_argument("--profile", required=True, help="Profile in config/local_paths.yaml, e.g. tom.")
    parser.add_argument("--db", required=True, help="Database handle in config/local_paths.yaml, e.g. IS_inventory_db.")
    parser.add_argument("--stage", nargs="+", choices=[*STAGE_ORDER, "all"], default=list(DEFAULT_STAGES),
                        help="Report stages. Default: inventory. 'all' selects all currently implemented stages.")
    parser.add_argument("--plots", action="store_true", help="Display figures for the selected report stages in interactive windows.")
    parser.add_argument("--write", nargs="*", choices=["tables", "plots", "all"], default=None,
                        help="Write beneath outputs/. No values: Excel workbook plus PNG/PDF plots. Or select tables/plots.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        stages = _normalise_stages(args.stage)
        write_modes = _normalise_write_values(args.write)
        config = load_local_paths_config(Path("config") / "local_paths.yaml")
        db_path = Path(resolve_db_path(args.profile, args.db, config).db_path)
        print("Resolved reporting request:")
        print(f"  DB HANDLE: {args.db}\n  DB:        {db_path}\n  STAGES:    {'; '.join(stages)}")
        print("  WRITE:     " + ("; ".join(sorted(write_modes)) if write_modes else "none"))
        if not db_path.is_file():
            print("\nERROR: Database file does not exist at the resolved path.")
            return 2
        result = build_model_report(db_path, stages=stages)
        print_report(result)
        output_dir = None
        created_at = datetime.now(timezone.utc)
        if write_modes:
            output_dir = create_report_run_directory(OUTPUT_ROOT, created_at_utc=created_at)
            print(f"\nOutput folder: {output_dir.resolve()}")
        plot_results = []
        if args.plots or "plots" in write_modes:
            # A file-only run must also work on a server with no GUI/display.
            if not args.plots:
                import matplotlib
                matplotlib.use("Agg")
            plot_results = create_report_plots(
                result, output_dir=output_dir if "plots" in write_modes else None,
                close_after_save=not args.plots,
            )
        workbook_path = None
        if "tables" in write_modes:
            workbook_path = write_report_workbook(result, output_dir=output_dir, created_at_utc=created_at)
            print(f"Excel workbook written to: {workbook_path.resolve()}")
        for plot in plot_results:
            for path in (plot.path, getattr(plot, "pdf_path", None)):
                if path:
                    print(f"Figure written to: {path.resolve()}")
        if plot_results:
            import matplotlib.pyplot as plt
            if args.plots:
                plt.show()
            for plot in plot_results:
                if plot.figure is not None:
                    plt.close(plot.figure)
        print(f"\nReporting complete. Tables: {len(result.tables)}; figures: {len(plot_results)}; workbooks: {int(workbook_path is not None)}.")
        return 0
    except Exception as exc:
        print(f"\nERROR: {exc}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
