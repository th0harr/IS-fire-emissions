"""Pure conversion of stored PMF-derived carbon stock into IS fire scenarios.

The SF responsibility split is retained: parameters, molecular conversions and
species calculations are separate modules. This calculation reads no files and
changes no database. It uses the existing dwelling carbon-stock intermediate
rows, preserving valid zero-count observations and category-specific samples.

For each carbon partition and fixed scenario:
    CO2 [kg] = initial carbon [kgC] * completeness * CO2 allocation * (44 / 12).

The mean is unconditional on item presence. Item conditional statistics retain
their upstream quantity>0 definition, including present non-carbon items whose
carbon contribution is zero. Quartiles describe inventory variation for a fixed
scenario, not scenario uncertainty. Scope means are converted directly; item
quartiles are never summed to fabricate dwelling or event quartiles.
"""
from __future__ import annotations

import math
from numbers import Integral, Real
from typing import Iterable, Mapping

from scripts.fire.emission_conversion_factors import C_TO_CO2
from scripts.fire.emission_parameters import (
    CO_STATUS,
    UNCERTAINTY_TYPE,
    EmissionScenario,
    validate_scenarios,
)


CARBON_PARTS = ("total", "fossil", "biog")
QUARTILE_STATISTICS = ("q25", "median", "q75")
CONDITIONAL_STATISTICS = ("mean", *QUARTILE_STATISTICS)
BALANCE_REL_TOLERANCE = 1e-8


def _stock(value: object, *, where: str) -> float | None:
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, Real)
            or not math.isfinite(value) or value < 0):
        raise ValueError(f"{where} must be finite and non-negative, or None.")
    return float(value)


def _check_balance(values: dict[str, float | None], *, where: str) -> None:
    total, fossil, biog = (values[part] for part in CARBON_PARTS)
    if total is None:
        return
    tolerance = BALANCE_REL_TOLERANCE * max(1.0, total)
    known_parts = [value for value in (fossil, biog) if value is not None]
    try:
        subtotal = math.fsum(known_parts)
    except OverflowError as exc:
        raise ValueError(f"{where}: carbon components exceed a finite total.") from exc
    if subtotal - total > tolerance:
        raise ValueError(f"{where}: known fossil/biogenic carbon exceeds total carbon.")
    if fossil is not None and biog is not None and abs(total - subtotal) > tolerance:
        raise ValueError(f"{where}: total carbon must equal fossil plus biogenic carbon.")


def _carbon_groups(*, item: bool) -> tuple[str, ...]:
    groups = ["expected_{part}_carbon_kgC"]
    if item:
        groups.extend(f"{s}_{{part}}_carbon_kgC" for s in QUARTILE_STATISTICS)
        groups.extend(f"{s}_{{part}}_carbon_if_present_kgC" for s in CONDITIONAL_STATISTICS)
    return tuple(groups)


def _prepare_rows(rows: Iterable[Mapping], *, item: bool) -> list[dict]:
    """Validate inputs once while preserving their original values and metadata."""
    prepared = []
    kind = "item" if item else "scope"
    for index, original in enumerate(rows):
        try:
            row = dict(original)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{kind} row {index} must be a keyed row or mapping.") from exc
        where = f"{kind} row {index} ({row.get('settlement_code')!r}, " \
                f"{row.get('item_name') if item else row.get('inventory_scope')!r})"
        for template in _carbon_groups(item=item):
            values = {}
            for part in CARBON_PARTS:
                field = template.format(part=part)
                if template.startswith("expected_") and field not in row:
                    raise ValueError(f"{where}: missing required carbon field {field}.")
                values[part] = _stock(row.get(field), where=f"{where}, {field}")
            _check_balance(values, where=f"{where}, {template}")
        if item:
            for part in CARBON_PARTS:
                for suffix in ("carbon_kgC", "carbon_if_present_kgC"):
                    values = [row.get(f"{s}_{part}_{suffix}") for s in QUARTILE_STATISTICS]
                    known = [float(v) for v in values if v is not None]
                    if any(a > b + BALANCE_REL_TOLERANCE * max(1.0, a, b)
                           for a, b in zip(known, known[1:])):
                        raise ValueError(f"{where}: {part} {suffix} quartiles are not ordered.")
        prepared.append(row)
    return prepared


def _scale(value: float | None, factor: float | int, *, where: str) -> float | None:
    # Missing data remain missing even when a zero multiplier is requested.
    if value is None:
        return None
    try:
        result = value * factor
    except OverflowError as exc:
        raise ValueError(f"{where}: emission calculation overflowed.") from exc
    if not math.isfinite(result):
        raise ValueError(f"{where}: emission calculation must remain finite.")
    return result


def _convert_row(row: dict, scenario: EmissionScenario, *, item: bool,
                 affected_dwellings: int) -> dict:
    converted = dict(row)
    effective_fraction = (
            scenario.combustion_completeness_factor
            * scenario.char_formation_factor
            * scenario.CO2_emission_factor
        )
    factor = effective_fraction * C_TO_CO2
    converted.update({
        "scenario": scenario.name,
        "scenario_label": scenario.label,
        "combustion_completeness_factor": scenario.combustion_completeness_factor,
        "CO2_emission_factor": scenario.CO2_emission_factor,
        "char_formation_factor": scenario.char_formation_factor,
        "effective_CO2_carbon_fraction": effective_fraction,
        "co2_kg_per_kgC": factor,
        "CO_emission_factor": None,
        "CO_status": CO_STATUS,
        "uncertainty_type": UNCERTAINTY_TYPE,
        "scenario_notes": scenario.notes,
    })
    for template in _carbon_groups(item=item):
        for part in CARBON_PARTS:
            source = template.format(part=part)
            target = source.replace("carbon", "CO2").replace("kgC", "kg")
            converted[target] = _scale(row.get(source), factor, where=target)
    for part in CARBON_PARTS:
        converted[f"expected_{part}_CO_kg"] = None
    if not item:
        converted["affected_dwellings"] = affected_dwellings
        for part in CARBON_PARTS:
            field = f"event_{part}_CO2_kg"
            converted[field] = _scale(converted[f"expected_{part}_CO2_kg"],
                                      affected_dwellings, where=field)
            converted[f"event_{part}_CO_kg"] = None
    return converted


def calculate_fire_emissions(
    item_rows: Iterable[Mapping],
    scope_rows: Iterable[Mapping],
    *,
    scenarios: Iterable[EmissionScenario] | None = None,
    affected_dwellings: int = 1,
) -> dict[str, list[dict]]:
    """Convert copied carbon-stock rows under each fixed sensitivity scenario.

    Inputs normally come from ``dwelling_item_carbon_stock`` and
    ``dwelling_carbon_stock``. The three ``expected_*_carbon_kgC`` keys are
    required in each row; None is a valid unresolved value. Item quantile and
    conditional keys are optional, with absent summaries output as None.

    Expected emissions ALWAYS describe one representative dwelling. Only scope
    ``event_*`` fields multiply by ``affected_dwellings``. A pooled row is its
    own representative-population scenario, not a total across settlements.
    Sample counts, provenance, source status and notes are preserved verbatim.
    CO fields are None because no CO calculation is performed.

    Raises ValueError for invalid factors, duplicate/empty scenarios, non-finite
    or negative carbon, inconsistent carbon partitions, unordered item quartiles,
    a non-positive/non-integral dwelling count, or numerical overflow.
    """
    if (isinstance(affected_dwellings, bool)
            or not isinstance(affected_dwellings, Integral) or affected_dwellings <= 0):
        raise ValueError("affected_dwellings must be a positive integer.")
    count = int(affected_dwellings)
    selected = validate_scenarios(scenarios)
    items = _prepare_rows(item_rows, item=True)
    scopes = _prepare_rows(scope_rows, item=False)
    return {
        "item_rows": [_convert_row(row, scenario, item=True, affected_dwellings=count)
                      for scenario in selected for row in items],
        "scope_rows": [_convert_row(row, scenario, item=False, affected_dwellings=count)
                       for scenario in selected for row in scopes],
    }
