"""Prepare PMF-derived IS dwelling fuel-load and fuel-load-density results.

Energy equals quantity multiplied by the resolved MJ per reference unit. The
coefficient already includes the relevant mass or area conversion. The shared
runner supplies validated inputs and owns provenance, transactions and writes.

Fuel-load density is expected energy divided by the matching group's mean
positive dwelling floor area. It describes a representative dwelling; energy
and geometry retain their independently eligible populations.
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


ENERGY_FACTOR = "fire_load_MJ_per_reference_unit"
EXPECTED_FIELDS = ("expected_fuel_load_MJ",)
TABLES = ("dwelling_item_fuel_load", "dwelling_fuel_load")
DENSITY_BASIS = "expected_load_over_mean_floor_area"


def _energy_factor(stock: dict, item_name: str) -> float | None:
    value = stock.get(ENERGY_FACTOR)
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0):
        raise ValueError(
            f"{item_name}: {ENERGY_FACTOR} must be finite and non-negative, or NULL."
        )
    return float(value)


def prepare_dwelling_fuel_load(context: OutputContext) -> dict[str, list[dict]]:
    """Prepare both energy tables without modifying the context or database."""
    detail_rows = []
    for settlement in context.groups:
        for item in context.items:
            name = item["item_name"]
            summary = context.quantities[settlement, name]
            stock = context.stocks.get(name, {})
            factor = _energy_factor(stock, name)
            row = item_identity(summary)
            observed = row["n_observations"] > 0
            present = row["n_present"] > 0

            row["expected_fuel_load_MJ"] = scale_statistic(
                summary["quantity_mean"] if observed else None, factor,
            )
            row["mean_fuel_load_if_present_MJ"] = scale_statistic(
                summary["quantity_mean_if_present"] if present else None, factor,
            )
            for statistic in ("q25", "median", "q75"):
                row[f"{statistic}_fuel_load_MJ"] = scale_statistic(
                    summary[f"quantity_{statistic}"] if observed else None, factor,
                )
                row[f"{statistic}_fuel_load_if_present_MJ"] = scale_statistic(
                    summary[f"quantity_{statistic}_if_present"] if present else None,
                    factor,
                )

            row["result_status"] = (
                "no_observations" if not observed else
                "complete" if row["expected_fuel_load_MJ"] is not None else "incomplete"
            )
            row["notes"] = join_notes(
                stock.get("resolution_notes"),
                "No eligible item observations." if not observed else None,
                "Energy per reference unit is unresolved." if factor is None else None,
                "Observed absence gives a zero expected contribution."
                if observed and not present and factor is None else None,
            )
            detail_rows.append(row)

    aggregate_rows = aggregate_expected_rows(context, detail_rows, EXPECTED_FIELDS)
    for row in aggregate_rows:
        area = context.floor_areas[row["settlement_code"]]
        mean_area = area["representative_floor_area_m2"]
        expected_energy = row["expected_fuel_load_MJ"]
        if mean_area is not None and (not math.isfinite(mean_area) or mean_area <= 0):
            raise ValueError("Representative floor area must be finite and positive, or NULL.")
        density = (
            expected_energy / mean_area
            if expected_energy is not None and mean_area is not None else None
        )
        if density is not None and not math.isfinite(density):
            raise ValueError("Fuel-load density is outside the supported numerical range.")
        row.update(
            n_floor_area=area["n_floor_area"],
            representative_floor_area_m2=mean_area,
            fuel_load_density_MJ_m2=density,
            density_basis=DENSITY_BASIS,
        )
        row["notes"] = join_notes(
            row.get("notes"),
            "Fuel-load density is unavailable because no positive floor-area "
            "observations are available." if mean_area is None else None,
        )
    return {TABLES[0]: detail_rows, TABLES[1]: aggregate_rows}


OUTPUT_SPEC = OutputSpec(
    name="fuel_load",
    tables=TABLES,
    stock_fields=(ENERGY_FACTOR,),
    prepare=prepare_dwelling_fuel_load,
    needs_floor_area=True,
    method_version="1",
)
