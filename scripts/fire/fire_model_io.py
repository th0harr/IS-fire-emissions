"""Read the validated IS carbon snapshot used by the simple emissions layer.

Carbon values come exclusively from the stored PMF-derived dwelling output
tables. Upstream PMFs and resolved item properties are read only to check their
signature, coverage and eligible samples. This module does not recalculate
carbon stocks, read individual survey responses into the emissions arithmetic,
or write to the inventory database. The caller owns the connection/transaction.
"""
from __future__ import annotations

from collections import Counter
import sqlite3

from scripts.inventory.build_dwelling_carbon_stock import OUTPUT_SPEC
from scripts.inventory.dwelling_outputs import CATEGORIES, SCOPES, load_output_context
from scripts.inventory.output_validation import validate_output_family


CATEGORY_LABELS = {
    "item_fixed": "Fixed inventory",
    "item_movable": "Movable inventory",
    "item_fuel": "Stored fuels",
}
SCOPE_LABELS = {**CATEGORY_LABELS, "whole_dwelling": "Whole dwelling"}
REBUILD_HINT = (
    "Run python -m scripts.model --profile <profile> --db <db> "
    "--type carbon_stock --apply, then rerun the emissions model."
)
VALIDATION_TABLES = (
    "item_quantity_pmf", "item_quantity_summary", "item_carbon_stock",
    "dwelling_resolved", "item_dictionary", "settlements",
)


def _records(conn: sqlite3.Connection, sql: str) -> list[dict]:
    cursor = conn.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor]


def load_inventory_carbon_snapshot(conn: sqlite3.Connection) -> dict:
    """Load current stored carbon results without changing their numeric values.

    Return ``item_rows``, ``scope_rows``, ``settlement_labels`` and ``metadata``.
    Rows keep every stored field, including NULLs, result status, independent
    category sample sizes, model build ID and input signature. Display labels
    are added, and pooled rows precede settlement rows in deterministic order.

    Empty, stale, mixed or inconsistent snapshots fail with a rebuild hint.
    Valid incomplete/no-observation rows are retained as such, rather than
    being silently excluded or converted to zero. A downstream calculation
    can therefore propagate the same completeness semantics as the inventory.
    No connection settings, row factory or transaction state are changed.
    """
    try:
        context = load_output_context(conn, (OUTPUT_SPEC,))
        item_rows, scope_rows, provenance = validate_output_family(
            conn, context, "carbon_stock", consumer="emissions model",
        )
        settlement_labels = {
            row["settlement_code"]: row["settlement_name"]
            for row in _records(conn, "SELECT settlement_code, settlement_name "
                                 "FROM settlements ORDER BY settlement_code")
        }
        item_labels = {
            row["item_name"]: row["item_description"] or row["item_name"].replace("_", " ")
            for row in _records(conn, "SELECT item_name, item_description FROM item_dictionary")
        }
    except (ValueError, sqlite3.DatabaseError) as exc:
        message = str(exc)
        if "--type carbon_stock --apply" not in message:
            message = f"{message} {REBUILD_HINT}"
        raise ValueError(f"Cannot load the stored inventory carbon snapshot: {message}") from exc

    def settlement_label(code):
        return "All settlements" if code is None else settlement_labels[code]

    for row in item_rows:
        row["item_label"] = item_labels[row["item_name"]]
        row["category_label"] = CATEGORY_LABELS[row["item_category"]]
        row["settlement_label"] = settlement_label(row["settlement_code"])
    item_rows.sort(key=lambda row: (
        row["settlement_code"] is not None, row["settlement_code"] or "",
        CATEGORIES.index(row["item_category"]), row["item_name"],
    ))
    for row in scope_rows:
        row["scope_label"] = SCOPE_LABELS[row["inventory_scope"]]
        row["category_label"] = row["scope_label"]
        row["settlement_label"] = settlement_label(row["settlement_code"])
    scope_rows.sort(key=lambda row: (
        row["settlement_code"] is not None, row["settlement_code"] or "",
        SCOPES.index(row["inventory_scope"]),
    ))

    metadata = {
        **provenance,
        "source_build_id": provenance["build_id"],
        "source_created_at_utc": provenance["created_at_utc"],
        "source_input_signature": provenance["input_signature"],
        "schema_version": conn.execute("PRAGMA user_version").fetchone()[0],
        "surveyed_dwellings": conn.execute("SELECT COUNT(*) FROM dwelling_observations").fetchone()[0],
        "resolved_dwellings": conn.execute("SELECT COUNT(*) FROM dwelling_resolved").fetchone()[0],
        "settlement_count": len(settlement_labels),
        "settlement_groups_including_pooled": len(context.groups),
        "inventory_item_count": len(context.items),
        **{f"eligible_{category.removeprefix('item_')}": context.category_counts[None, category]
           for category in CATEGORIES},
        "output_provenance": [dict(provenance)],
        "output_statuses": {
            table: dict(Counter(row["result_status"] for row in rows))
            for table, rows in zip(OUTPUT_SPEC.tables, (item_rows, scope_rows))
        },
        "carbon_value_source_tables": list(OUTPUT_SPEC.tables),
        "validation_source_tables": list(VALIDATION_TABLES),
        "source_tables": "; ".join((*VALIDATION_TABLES, *OUTPUT_SPEC.tables)),
        "validation": (
            "Read-only stored carbon snapshot. Output coverage, sample sizes, result statuses, "
            "aggregate consistency, carbon balance and shared provenance checked. The source "
            "input signature matches current PMFs and resolved item properties. No carbon "
            "output was recalculated or written."
        ),
        "population_basis": (
            "Representative dwelling from marginal item PMFs, including valid item-absence "
            "zeros. Inventory categories retain their independent eligible populations."
        ),
    }
    return {
        "item_rows": item_rows,
        "scope_rows": scope_rows,
        "settlement_labels": settlement_labels,
        "metadata": metadata,
    }
