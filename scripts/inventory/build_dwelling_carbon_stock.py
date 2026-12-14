"""Prepare PMF-derived IS dwelling carbon-stock results.

The shared output runner supplies validated quantity distributions, resolved
item properties and category population metadata. This module performs only
the carbon calculations: the runner owns provenance, transactions and writes.

Each resolved carbon coefficient is in kgC per item reference unit. Expected
values retain the complete quantity PMF, including valid absence zeros.
Conditional summaries use positive item quantities, even when their carbon
contribution is zero. Category and dwelling totals sum expected contributions;
item quartiles are never added to create aggregate quartiles.
"""
from __future__ import annotations

import math

from scripts.inventory.dwelling_outputs import (
    OutputContext,
    OutputSpec,
    aggregate_expected_rows,
    item_identity,
    join_notes,
    scale_statistic,
)


CARBON_FACTORS = {
    "total": "carbon_total_kg",
    "fossil": "carbon_fossil_kg",
    "biog": "carbon_biog_kg",
}
EXPECTED_FIELDS = tuple(f"expected_{part}_carbon_kgC" for part in CARBON_FACTORS)
TABLES = ("dwelling_item_carbon_stock", "dwelling_carbon_stock")


def _check_carbon_balance(
    total: float | None,
    fossil: float | None,
    biogenic: float | None,
    *,
    where: str,
) -> None:
    """Use the same conservation tolerance as the result-table constraint."""
    if total is None or fossil is None or biogenic is None:
        return
    if abs(total - fossil - biogenic) > 1e-8 * max(1.0, total):
        raise ValueError(
            f"{where}: total carbon does not equal fossil plus biogenic carbon."
        )


def _carbon_factors(stock: dict, item_name: str) -> dict[str, float | None]:
    factors = {}
    for part, field in CARBON_FACTORS.items():
        value = stock.get(field)
        if value is not None:
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value < 0):
                raise ValueError(
                    f"{item_name}: {field} must be finite and non-negative, or NULL."
                )
            value = float(value)
        factors[part] = value
    _check_carbon_balance(
        factors["total"], factors["fossil"], factors["biog"],
        where=f"{item_name} reference properties",
    )
    return factors


def prepare_dwelling_carbon_stock(context: OutputContext) -> dict[str, list[dict]]:
    """Prepare both carbon tables without modifying the context or database."""
    detail_rows = []
    for settlement in context.groups:
        for item in context.items:
            name = item["item_name"]
            summary = context.quantities[settlement, name]
            stock = context.stocks.get(name, {})
            factors = _carbon_factors(stock, name)
            row = item_identity(summary)
            observed = row["n_observations"] > 0
            present = row["n_present"] > 0

            for part, factor in factors.items():
                row[f"expected_{part}_carbon_kgC"] = scale_statistic(
                    summary["quantity_mean"] if observed else None, factor,
                )
                row[f"mean_{part}_carbon_if_present_kgC"] = scale_statistic(
                    summary["quantity_mean_if_present"] if present else None,
                    factor,
                )
                for statistic in ("q25", "median", "q75"):
                    row[f"{statistic}_{part}_carbon_kgC"] = scale_statistic(
                        summary[f"quantity_{statistic}"] if observed else None,
                        factor,
                    )
                    row[f"{statistic}_{part}_carbon_if_present_kgC"] = scale_statistic(
                        summary[f"quantity_{statistic}_if_present"] if present else None,
                        factor,
                    )

            row["result_status"] = (
                "no_observations" if not observed else
                "complete" if all(row[field] is not None for field in EXPECTED_FIELDS)
                else "incomplete"
            )
            missing = [part for part, factor in factors.items() if factor is None]
            row["notes"] = join_notes(
                stock.get("resolution_notes"),
                "No eligible item observations." if not observed else None,
                "Unresolved carbon per reference unit: " + ", ".join(missing) + "."
                if missing else None,
                "Observed absence gives a zero expected contribution."
                if observed and not present and missing else None,
            )
            _check_carbon_balance(
                *(row[field] for field in EXPECTED_FIELDS),
                where=f"{settlement or 'pooled'}, {name}",
            )
            detail_rows.append(row)

    aggregate_rows = aggregate_expected_rows(context, detail_rows, EXPECTED_FIELDS)
    for row in aggregate_rows:
        _check_carbon_balance(
            *(row[field] for field in EXPECTED_FIELDS),
            where=f"{row['settlement_code'] or 'pooled'}, {row['inventory_scope']}",
        )
    return {TABLES[0]: detail_rows, TABLES[1]: aggregate_rows}


OUTPUT_SPEC = OutputSpec(
    name="carbon_stock",
    tables=TABLES,
    stock_fields=tuple(CARBON_FACTORS.values()),
    prepare=prepare_dwelling_carbon_stock,
    needs_floor_area=False,
    method_version="1",
)
