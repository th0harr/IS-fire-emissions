"""Read stored PMF-derived carbon, energy and density results for reporting.

The model owns calculation and persistence. This module verifies the stored
snapshot, arranges its values in the existing IS report-table contract, and
supplies presentation metadata. It never calls an output builder or writes SQL.
New output families can register their labels and statistical columns below.
"""
from __future__ import annotations

from collections import Counter
import sqlite3
from typing import Any, Callable, Sequence

from scripts.inventory.build_dwelling_outputs import OUTPUT_BUILDERS
from scripts.inventory.dwelling_outputs import (
    CATEGORIES, SCOPES, SAMPLE_FIELDS, load_output_context,
)
from scripts.inventory.output_validation import (
    PROVENANCE_FIELDS, metric_columns as _metric_columns, statistic_fields,
    validate_output_family,
)


CATEGORY_LABELS = {
    "item_fixed": "Fixed inventory",
    "item_movable": "Movable inventory",
    "item_fuel": "Stored fuels",
}
SCOPE_LABELS = {**CATEGORY_LABELS, "whole_dwelling": "Whole dwelling"}
SAMPLE_LABELS = {
    "n_fixed": "Eligible fixed-inventory sample (n)",
    "n_movable": "Eligible movable-inventory sample (n)",
    "n_fuel": "Eligible stored-fuel sample (n)",
    "n_floor_area": "Eligible floor-area sample (n)",
}
PRESENCE_NOTE = (
    "Means and unconditional quartiles include valid zero quantities. If-present "
    "statistics condition on item quantity > 0, even when that item's carbon or "
    "energy contribution is zero. Conditional quartiles describe variation among "
    "present items; they are not uncertainty bounds on the unconditional mean."
)
DENSITY_NOTE = (
    "Fuel-load density = expected fuel load / mean positive floor area for the "
    "same settlement or pooled group. Fixed inventory, movable inventory, stored "
    "fuels and floor area retain their independently eligible samples. This is "
    "a representative-dwelling estimate, not the mean of dwelling-level ratios."
)
TOTAL_NOTE = (
    "Category and whole-dwelling values sum stored item expectations. Each "
    "category retains its own eligible population. Aggregate quartiles are not "
    "available from marginal item PMFs and are not constructed by adding item quartiles."
)
IDENTITY_COLUMNS = [
    "category_label", "item_name", "item_label", "reference_unit",
    "n_observations", "n_present", "occurrence_probability",
]
BASE_LABELS = {
    "settlement_label": "Settlement", "settlement_code": "Settlement code",
    "category_label": "Inventory category", "item_name": "Item code",
    "item_label": "Item", "reference_unit": "Input reference unit",
    "n_observations": "Eligible item observations (n)",
    "n_present": "Present observations (n+)",
    "occurrence_probability": "Occurrence (%)", "result_status": "Result status",
    "build_id": "Model build ID", "created_at_utc": "Model build time (UTC)",
    "input_signature": "Input signature", "notes": "Model notes",
}


def _metric(key: str, title: str, unit: str, stem: str, name_prefix: str) -> dict:
    return {
        "key": key, "title": title, "unit": unit, "name_prefix": name_prefix,
        **statistic_fields(stem, unit),
    }


OUTPUT_REPORTS = {
    "carbon_stock": {
        "prefix": "carbon", "folder": "carbon_stock", "title": "Carbon stock", "unit": "kgC",
        "metrics": [_metric(part, title, "kgC", f"{part}_carbon", f"carbon_{part}")
                    for part, title in (("total", "Total carbon stock"),
                                        ("fossil", "Fossil carbon stock"),
                                        ("biog", "Biogenic carbon stock"))],
    },
    "fuel_load": {
        "prefix": "fuel", "folder": "fuel_load", "title": "Fuel load", "unit": "MJ",
        "metrics": [_metric("fuel", "Fuel load", "MJ", "fuel_load", "fuel")],
    },
}


def _records(conn: sqlite3.Connection, sql: str) -> list[dict]:
    cursor = conn.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor]


def _display_groups(settlement_labels: dict) -> list[tuple[Any, str]]:
    return [(None, "pooled"), *[(code, code) for code in settlement_labels]]


def _wide_labels(settlement_labels: dict, *, item: bool = False) -> dict:
    return {"item_label" if item else "statistic_label": "Item" if item else "Statistic",
            "unit": "Unit", "pooled": "All settlements", **settlement_labels}


def _sample_rows(totals: dict, settlement_labels: dict, fields: Sequence[str]) -> list[dict]:
    return [{"_row_type": "sample_size", "metric": field,
             "statistic_label": SAMPLE_LABELS[field], "unit": "",
             **{column: totals[group, "whole_dwelling"][field]
                for group, column in _display_groups(settlement_labels)}} for field in fields]


def _stored_row(metric: str, label: str, unit: str, totals: dict,
                settlement_labels: dict, scope: str, field: str) -> dict:
    return {"metric": metric, "statistic_label": label, "unit": unit,
            **{column: totals[group, scope][field]
               for group, column in _display_groups(settlement_labels)}}


def _summary_plot(totals: dict, settlement_labels: dict, *, output_type: str,
                  folder: str, name: str, title: str, unit: str, field: str) -> dict:
    rows = []
    for group, _ in _display_groups(settlement_labels):
        whole = totals[group, "whole_dwelling"]
        rows.append({"settlement_code": group,
                     "label": "All settlements (pooled)" if group is None else settlement_labels[group],
                     **{key: whole.get(key) for key in (*SAMPLE_FIELDS.values(), "n_floor_area")},
                     **{key: totals[group, scope][field] for key, scope in
                        (("fixed_value", "item_fixed"), ("movable_value", "item_movable"), ("fuel_value", "item_fuel"))},
                     "total_value": whole[field], "result_status": whole["result_status"]})
    return {"kind": "stacked_inventory", "output_type": output_type, "folder": folder,
            "name": name, "title": title, "unit": unit, "rows": rows,
            "total_column": "total_value",
            "segments": [{"column": "fixed_value", "label": "Fixed inventory"},
                         {"column": "movable_value", "label": "Movable inventory"},
                         {"column": "fuel_value", "label": "Stored fuels"}]}


def _detail_labels(metrics: list[dict]) -> dict:
    labels = dict(BASE_LABELS)
    for metric in metrics:
        name = metric["title"]
        unit = metric["unit"]
        labels[metric["mean"]] = f"{name}: mean, all eligible ({unit})"
        labels[metric["conditional_mean"]] = f"{name}: mean, if present ({unit})"
        for stat, label in (("q25", "Q25"), ("median", "Median"), ("q75", "Q75")):
            labels[metric[stat]] = f"{name}: {label}, if present ({unit})"
            labels[metric[f"unconditional_{stat}"]] = f"{name}: {label}, all eligible ({unit})"
    return labels


def _build_family_tables(family: str, details: list[dict], aggregate_rows: list[dict],
                         settlement_labels: dict, table_class: Callable) -> list:
    config = OUTPUT_REPORTS[family]
    prefix, metrics, unit = config["prefix"], config["metrics"], config["unit"]
    by_scope = {(row["settlement_code"], row["inventory_scope"]): row for row in aggregate_rows}
    by_item = {(row["settlement_code"], row["item_name"]): row for row in details}
    pooled = [row for row in details if row["settlement_code"] is None]
    summary_rows = _sample_rows(by_scope, settlement_labels, list(SAMPLE_FIELDS.values()))
    summary_notes = {}
    for metric in metrics:
        for scope in SCOPES:
            row = _stored_row(f"{scope}_{metric['key']}", f"{SCOPE_LABELS[scope]}: {metric['title'].lower()}",
                              unit, by_scope, settlement_labels, scope, metric["mean"])
            for group, column in _display_groups(settlement_labels):
                source = by_scope[group, scope]
                summary_notes[len(summary_rows), column] = (
                    f"Result status: {source['result_status']}\n"
                    f"Resolved items: {source['n_items_resolved']} / {source['n_items_expected']}\n"
                    f"{source.get('notes') or ''}"
                )
            summary_rows.append(row)
    tables = [table_class(
        stage=family, name=f"{prefix}_scope_summary", title=f"{config['title']} by settlement",
        rows=summary_rows, columns=["statistic_label", "unit", "pooled", *settlement_labels],
        worksheet_name=f"{prefix}_summary", output_type=prefix,
        column_labels=_wide_labels(settlement_labels), applied_groupings=["settlement"],
        description="Expected contributions per representative dwelling, including valid item-absence zeros.",
        summary_lines=[TOTAL_NOTE, "Sample sizes are category eligibility counts; actual item n is retained in the detail sheets."],
        cell_notes=summary_notes,
        plot_settings=_summary_plot(by_scope, settlement_labels, output_type=prefix, folder=config["folder"],
                                    name=f"{prefix}_by_settlement", title=f"{config['title']} by settlement",
                                    unit=unit, field=metrics[0]["mean"]),
    )]
    for category, label in CATEGORY_LABELS.items():
        suffix = category.removeprefix("item_")
        sheet_suffix = "stored" if family == "fuel_load" and suffix == "fuel" else suffix
        category_items = [row for row in pooled if row["item_category"] == category]
        for metric in metrics:
            rows = [{"_row_type": "sample_size", "item_label": "Eligible sample size (n)", "unit": "",
                     **{column: by_scope[group, "whole_dwelling"][SAMPLE_FIELDS[category]]
                        for group, column in _display_groups(settlement_labels)}}]
            comments = {}
            for item in category_items:
                row = {"item_label": item["item_label"], "unit": unit}
                for group, column in _display_groups(settlement_labels):
                    detail = by_item[group, item["item_name"]]
                    row[column] = detail[metric["mean"]]
                    comments[len(rows), column] = (
                        f"Item: {item['item_name']}\nEligible item observations: {detail['n_observations']}\n"
                        f"Present observations: {detail['n_present']}\nResult status: {detail['result_status']}\n"
                        f"{detail.get('notes') or ''}"
                    )
                rows.append(row)
            tables.append(table_class(
                stage=family, name=f"{prefix}_{suffix}_{metric['key']}_mean",
                title=f"{label}: mean {metric['title'].lower()} per eligible dwelling", rows=rows,
                columns=["item_label", "unit", "pooled", *settlement_labels],
                column_labels=_wide_labels(settlement_labels, item=True),
                worksheet_name=f"{prefix}_{sheet_suffix}", output_type=prefix,
                applied_groupings=["settlement"], cell_notes=comments,
                description="Unconditional PMF means include valid absence zeros. All items on this table share the output unit.",
                summary_lines=["The n row gives category eligibility; item-specific n and present counts are in cell comments and the detail sheets."],
            ))
    columns = [*IDENTITY_COLUMNS, *[field for metric in metrics for field in _metric_columns(metric)],
               "result_status", "notes", *PROVENANCE_FIELDS]
    for name, title, rows, worksheet, extra_columns in (
        (f"{prefix}_item_summary", f"Pooled {config['title'].lower()} statistics", pooled, f"{prefix}_pooled", []),
        (f"{prefix}_item_statistics", f"{config['title']} statistics by settlement and pooled", details,
         f"{prefix}_all_stats", ["settlement_label", "settlement_code"]),
    ):
        tables.append(table_class(
            stage=family, name=name, title=title, rows=rows, columns=[*extra_columns, *columns],
            worksheet_name=worksheet, output_type=prefix, filterable=True,
            column_labels=_detail_labels(metrics), description=PRESENCE_NOTE,
            applied_groupings=["settlement"] if extra_columns else [],
            summary_lines=["Blank results are undefined or unresolved; valid zero contributions remain numeric zero.",
                           "Pooled rows are labelled All settlements and have a blank database settlement code. Do not add them to individual-settlement rows."],
            plot_settings=({"kind": "item_distribution", "output_type": prefix, "folder": config["folder"],
                            "metrics": metrics} if not extra_columns else {}),
        ))
    return tables


def _build_density_table(aggregate_rows: list[dict], settlement_labels: dict, table_class: Callable):
    totals = {(row["settlement_code"], row["inventory_scope"]): row for row in aggregate_rows}
    rows = _sample_rows(totals, settlement_labels, [*SAMPLE_FIELDS.values(), "n_floor_area"])
    metrics = [
        ("fixed_fuel_load_MJ", "Fixed inventory: expected fuel load", "MJ", "item_fixed", "expected_fuel_load_MJ"),
        ("movable_fuel_load_MJ", "Movable inventory: expected fuel load", "MJ", "item_movable", "expected_fuel_load_MJ"),
        ("stored_fuel_load_MJ", "Stored fuels: expected fuel load", "MJ", "item_fuel", "expected_fuel_load_MJ"),
        ("expected_fuel_load_MJ", "Whole dwelling: expected fuel load", "MJ", "whole_dwelling", "expected_fuel_load_MJ"),
        ("representative_floor_area_m2", "Mean positive dwelling floor area", "m²", "whole_dwelling", "representative_floor_area_m2"),
        ("fixed_density_MJ_m2", "Fixed inventory: fuel-load density", "MJ/m²", "item_fixed", "fuel_load_density_MJ_m2"),
        ("movable_density_MJ_m2", "Movable inventory: fuel-load density", "MJ/m²", "item_movable", "fuel_load_density_MJ_m2"),
        ("stored_density_MJ_m2", "Stored fuels: fuel-load density", "MJ/m²", "item_fuel", "fuel_load_density_MJ_m2"),
        ("fuel_load_density_MJ_m2", "Whole dwelling: fuel-load density", "MJ/m²", "whole_dwelling", "fuel_load_density_MJ_m2"),
    ]
    comments = {}
    for key, label, unit, scope, field in metrics:
        for group, column in _display_groups(settlement_labels):
            source = totals[group, scope]
            comments[len(rows), column] = (
                f"Fuel-load status: {source['result_status']}\n"
                f"Density basis: {source['density_basis']}\n{source.get('notes') or ''}"
            )
        rows.append(_stored_row(key, label, unit, totals, settlement_labels, scope, field))
    return table_class(
        stage="fuel_load_density", name="fuel_density_summary", title="Fuel-load density by settlement",
        rows=rows, columns=["statistic_label", "unit", "pooled", *settlement_labels],
        worksheet_name="fuel_density_summary", output_type="fuel_density",
        column_labels=_wide_labels(settlement_labels), applied_groupings=["settlement"],
        description=DENSITY_NOTE,
        summary_lines=["The four n rows describe separate eligible samples; there is no common dwelling sample size.",
                       "Blank density means expected load or mean positive floor area is unavailable. Aggregate quartiles are not estimated."],
        cell_notes=comments,
        plot_settings=_summary_plot(totals, settlement_labels, output_type="fuel_density", folder="fuel_load_density",
                                    name="fuel_density_by_settlement", title="Fuel-load density by settlement",
                                    unit="MJ/m²", field="fuel_load_density_MJ_m2"),
    )


def build_calculated_report_tables(conn: sqlite3.Connection, stages: Sequence[str],
                                   table_class: Callable) -> tuple[list, dict]:
    """Return selected report tables without recalculating or updating results."""
    families = [family for family in OUTPUT_REPORTS
                if family in stages or (family == "fuel_load" and "fuel_load_density" in stages)]
    if not families:
        return [], {}
    context = load_output_context(conn, tuple(OUTPUT_BUILDERS[family] for family in families))
    settlement_labels = {row["settlement_code"]: row["settlement_name"]
                         for row in _records(conn, "SELECT * FROM settlements ORDER BY settlement_code")}
    item_labels = {row["item_name"]: row["item_description"] or row["item_name"].replace("_", " ")
                   for row in _records(conn, "SELECT item_name, item_description FROM item_dictionary")}
    tables, provenance, statuses = [], [], {}
    sources = ["item_quantity_pmf", "item_quantity_summary", "item_carbon_stock",
               "dwelling_resolved", "item_dictionary", "settlements"]
    if context.floor_areas:
        sources.extend(["dwelling_geometry_pmf", "dwelling_geometry_summary"])
    for family in families:
        details, aggregates, source = validate_output_family(conn, context, family)
        provenance.append(source)
        spec = OUTPUT_BUILDERS[family]
        sources.extend(spec.tables)
        for table_name, rows in zip(spec.tables, (details, aggregates)):
            statuses[table_name] = dict(Counter(row["result_status"] for row in rows))
        for row in details:
            row["item_label"] = item_labels[row["item_name"]]
            row["category_label"] = CATEGORY_LABELS[row["item_category"]]
            row["settlement_label"] = ("All settlements" if row["settlement_code"] is None
                                       else settlement_labels[row["settlement_code"]])
        details.sort(key=lambda row: (row["settlement_code"] is not None, row["settlement_code"] or "",
                                     list(CATEGORIES).index(row["item_category"]), row["item_name"]))
        if family in stages:
            tables.extend(_build_family_tables(family, details, aggregates, settlement_labels, table_class))
        if family == "fuel_load" and "fuel_load_density" in stages:
            tables.append(_build_density_table(aggregates, settlement_labels, table_class))
    metadata = {
        "model_name": "Informal Settlements inventory outputs", "input_type": "IS survey",
        "schema_version": conn.execute("PRAGMA user_version").fetchone()[0],
        "surveyed_dwellings": conn.execute("SELECT COUNT(*) FROM dwelling_observations").fetchone()[0],
        "resolved_dwellings": conn.execute("SELECT COUNT(*) FROM dwelling_resolved").fetchone()[0],
        "settlement_count": len(settlement_labels), "inventory_item_count": len(context.items),
        **{f"eligible_{category.removeprefix('item_')}": context.category_counts[None, category]
           for category in CATEGORIES},
        "presence_note": PRESENCE_NOTE, "density_note": DENSITY_NOTE if "fuel_load_density" in stages else "",
        "output_provenance": provenance, "output_statuses": statuses,
        "source_tables": "; ".join(sources),
        "validation": ("Read-only snapshot. Stored output coverage, sample sizes, result status, aggregate consistency "
                       "and per-family provenance checked; input signatures match the current PMFs and resolved properties. "
                       "No model outputs recalculated or written."),
        "blank_values": "Unresolved or undefined statistics are blank. Observed absence and resolved zero contributions remain zero.",
    }
    if context.floor_areas:
        metadata["eligible_floor_area"] = context.floor_areas[None]["n_floor_area"]
    return tables, metadata
