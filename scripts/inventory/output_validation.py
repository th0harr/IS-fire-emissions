"""Validate stored PMF-derived dwelling outputs for any downstream consumer.

This is the shared read-only validation formerly owned by the report reader.
It verifies the existing result snapshot against current input provenance,
coverage, sample sizes, statuses and accounting identities. It does not call
calculation functions, replace results, or depend on reporting modules.
"""
from __future__ import annotations

from datetime import datetime
import math
import sqlite3
from typing import Any

from scripts.inventory.build_dwelling_outputs import OUTPUT_BUILDERS
from scripts.inventory.dwelling_outputs import (
    CATEGORIES, SCOPES, SAMPLE_FIELDS, input_signature,
)


PROVENANCE_FIELDS = ("build_id", "created_at_utc", "input_signature")


def statistic_fields(stem: str, unit: str) -> dict[str, str]:
    """Describe stored statistic columns independently of presentation labels."""
    return {
        "mean": f"expected_{stem}_{unit}",
        "conditional_mean": f"mean_{stem}_if_present_{unit}",
        **{stat: f"{stat}_{stem}_if_present_{unit}" for stat in ("q25", "median", "q75")},
        **{f"unconditional_{stat}": f"{stat}_{stem}_{unit}" for stat in ("q25", "median", "q75")},
    }


FAMILY_STATISTICS = {
    "carbon_stock": tuple(statistic_fields(f"{part}_carbon", "kgC")
                          for part in ("total", "fossil", "biog")),
    "fuel_load": (statistic_fields("fuel_load", "MJ"),),
}


def _records(conn: sqlite3.Connection, sql: str) -> list[dict]:
    cursor = conn.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor]


def _hint(family: str) -> str:
    return (f"Run python -m scripts.model --profile <profile> --db <db> "
            f"--type {family} --apply, then rerun this report.")


def _fail(family: str, message: str) -> None:
    raise ValueError(f"{family}: {message} {_hint(family)}")


def _numeric(value: Any, family: str, where: str) -> None:
    if value is not None and (not isinstance(value, (int, float))
                              or not math.isfinite(value) or value < 0):
        _fail(family, f"{where} must be finite and non-negative, or NULL.")


def _equal(actual: Any, expected: Any, family: str, where: str) -> None:
    if expected is None:
        equal = actual is None
    else:
        equal = (actual is not None and isinstance(actual, (int, float))
                 and math.isfinite(actual)
                 and math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-10))
    if not equal:
        _fail(family, f"Stored {where} is inconsistent with the model snapshot.")


def metric_columns(metric: dict) -> list[str]:
    return [metric["mean"], metric["q25"], metric["median"], metric["q75"],
            metric["conditional_mean"],
            *[metric[f"unconditional_{stat}"] for stat in ("q25", "median", "q75")]]


def _validate_output_family(conn, context, family: str) -> tuple[list[dict], list[dict], dict]:
    """Check provenance and stored-result consistency; do not rebuild outputs."""
    spec = OUTPUT_BUILDERS[family]
    metrics = FAMILY_STATISTICS[family]
    value_fields = [metric["mean"] for metric in metrics]
    statistic_fields = [field for metric in metrics for field in metric_columns(metric)]
    common = {"settlement_code", "result_status", "notes", *PROVENANCE_FIELDS}
    required = (
        common | {"item_category", "item_name", "reference_unit", "n_observations",
                  "n_present", "occurrence_probability", *statistic_fields},
        common | {"inventory_scope", *SAMPLE_FIELDS.values(), "n_items_expected",
                  "n_items_resolved", *value_fields},
    )
    if spec.needs_floor_area:
        required[1].update({"n_floor_area", "representative_floor_area_m2",
                            "fuel_load_density_MJ_m2", "density_basis"})
    loaded = []
    for table, fields in zip(spec.tables, required):
        found = {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')}
        if fields - found:
            _fail(family, f"Required table/columns missing in {table}: {', '.join(sorted(fields - found))}.")
        rows = _records(conn, f'SELECT * FROM "{table}"')
        if not rows:
            _fail(family, f"Stored results are empty in {table}.")
        loaded.append(rows)
    details, totals = loaded
    all_rows = [*details, *totals]
    provenance = {}
    for field in PROVENANCE_FIELDS:
        values = {row[field] for row in all_rows}
        if len(values) != 1 or any(not isinstance(value, str) or not value.strip() for value in values):
            _fail(family, f"Mixed or missing {field} in the stored result tables.")
        provenance[field] = values.pop()
    try:
        timestamp = datetime.fromisoformat(provenance["created_at_utc"].replace("Z", "+00:00"))
        if timestamp.utcoffset() is None:
            raise ValueError("missing timezone")
    except (TypeError, ValueError):
        _fail(family, "Invalid created_at_utc in stored results.")
    if provenance["input_signature"] != input_signature(context, spec):
        _fail(family, "Stored results are stale: the input signature differs from the current PMFs or item properties.")

    by_item = {(row["settlement_code"], row["item_name"]): row for row in details}
    if len(by_item) != len(details) or by_item.keys() != context.quantities.keys():
        _fail(family, "Stored item/settlement coverage is incomplete or duplicated.")
    for key, row in by_item.items():
        source = context.quantities[key]
        where = f"{key[0] or 'All settlements'} / {key[1]}"
        for field in ("item_category", "reference_unit", "n_observations", "n_present"):
            if row[field] != source[field]:
                _fail(family, f"{where}: stored {field} disagrees with the current PMF.")
        _equal(row["occurrence_probability"], source["occurrence_probability"], family, where + "/occurrence")
        n, n_present = row["n_observations"], row["n_present"]
        status = ("no_observations" if not n else
                  "complete" if all(row[field] is not None for field in value_fields) else "incomplete")
        if row["result_status"] != status:
            _fail(family, f"{where}: stored result_status disagrees with its values.")
        for metric in metrics:
            for field in metric_columns(metric):
                _numeric(row[field], family, where + "/" + field)
                conditional = "if_present" in field
                if (not n or (conditional and not n_present)) and row[field] is not None:
                    _fail(family, f"{where}: a statistic without observations must be NULL.")
            if n and not n_present:
                _equal(row[metric["mean"]], 0.0, family, where + "/absent-item expectation")
            if n_present and row[metric["mean"]] is not None:
                conditional_mean = row[metric["conditional_mean"]]
                if conditional_mean is None:
                    _fail(family, f"{where}: a resolved positive item has no conditional mean.")
                _equal(row[metric["mean"]], conditional_mean * n_present / n,
                       family, where + "/unconditional and conditional means")
            for prefix in ("", "unconditional_"):
                values = [row[metric[prefix + stat]] for stat in ("q25", "median", "q75")]
                if all(value is not None for value in values) and values != sorted(values):
                    _fail(family, f"{where}: quartiles are out of order.")

    by_scope = {(row["settlement_code"], row["inventory_scope"]): row for row in totals}
    expected_keys = {(group, scope) for group in context.groups for scope in SCOPES}
    if len(by_scope) != len(totals) or by_scope.keys() != expected_keys:
        _fail(family, "Stored aggregate settlement/scope coverage is incomplete or duplicated.")
    for (group, scope), row in by_scope.items():
        categories = CATEGORIES if scope == "whole_dwelling" else (scope,)
        selected = [by_item[group, item["item_name"]] for item in context.items
                    if item["item_category"] in categories]
        counts = [context.category_counts[group, category] for category in categories]
        for category, field in SAMPLE_FIELDS.items():
            expected_n = context.category_counts[group, category] if category in categories else None
            _equal(row[field], expected_n, family, f"{group!r}/{scope}/{field}")
        _equal(row["n_items_expected"], len(selected), family, f"{group!r}/{scope}/item coverage")
        _equal(row["n_items_resolved"], sum(item["result_status"] == "complete" for item in selected),
               family, f"{group!r}/{scope}/resolved items")
        for field in value_fields:
            values = [item[field] for item in selected]
            expected = math.fsum(values) if all(counts) and all(v is not None for v in values) else None
            _equal(row[field], expected, family, f"{group!r}/{scope}/{field}")
        status = ("no_observations" if not any(counts) else
                  "complete" if all(row[field] is not None for field in value_fields) else "incomplete")
        if row["result_status"] != status:
            _fail(family, f"{group!r}/{scope}: aggregate status is inconsistent.")
        if spec.needs_floor_area:
            area = context.floor_areas[group]
            for field in ("n_floor_area", "representative_floor_area_m2"):
                _equal(row[field], area[field], family, f"{group!r}/{scope}/{field}")
            energy, mean_area = row["expected_fuel_load_MJ"], row["representative_floor_area_m2"]
            expected = energy / mean_area if energy is not None and mean_area is not None else None
            _equal(row["fuel_load_density_MJ_m2"], expected, family, f"{group!r}/{scope}/fuel-load density")
            if row["density_basis"] != "expected_load_over_mean_floor_area":
                _fail(family, f"{group!r}/{scope}: unsupported density basis.")
    if family == "carbon_stock":
        for row in all_rows:
            values = [row[field] for field in value_fields]
            if all(value is not None for value in values):
                _equal(values[0], values[1] + values[2], family, "total/fossil/biogenic carbon balance")
    provenance["output_type"] = family
    return details, totals, provenance


def validate_output_family(conn: sqlite3.Connection, context, family: str, *,
                           consumer: str = "report") -> tuple[list[dict], list[dict], dict]:
    """Return validated stored item rows, scope rows and their shared provenance.

    ``context`` must be obtained with ``load_output_context`` for this family.
    The caller owns the connection and any read transaction. Undefined and
    incomplete values remain NULL; validation never fills them with zeros.
    The default failure hint preserves the existing report-reader behaviour.
    """
    if family not in OUTPUT_BUILDERS or family not in FAMILY_STATISTICS:
        raise ValueError(f"Unsupported stored output family: {family!r}.")
    try:
        return _validate_output_family(conn, context, family)
    except ValueError as exc:
        if consumer == "report":
            raise
        message = str(exc).replace("then rerun this report.", f"then rerun the {consumer}.")
        raise ValueError(message) from exc
