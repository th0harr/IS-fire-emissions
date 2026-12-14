"""Shared inputs and statistics for PMF-derived representative dwelling outputs.

The SF preparation/write separation is retained. Numerical inventory estimates
come from the existing quantity PMFs and summaries. The only query of resolved
survey dwellings obtains grouped category sample sizes for reporting metadata;
no dwelling-level stock or energy calculations take place here.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
import sqlite3
from typing import Callable

from scripts.inventory.build_inventory_distributions import (
    ELIGIBILITY_FIELDS, QUANTILES, fetch_rows, geometry_statistics,
    inverse_cdf, item_statistics,
)
from scripts.inventory.init_IS_inventory_db import SCHEMA_VERSION
from scripts.inventory.statistical_outputs import OUTPUT_TABLES


CATEGORIES = ('item_fixed', 'item_movable', 'item_fuel')
SCOPES = (*CATEGORIES, 'whole_dwelling')
SAMPLE_FIELDS = {
    'item_fixed': 'n_fixed', 'item_movable': 'n_movable', 'item_fuel': 'n_fuel',
}
IDENTITY_FIELDS = (
    'settlement_code', 'item_category', 'item_name', 'reference_unit',
    'n_observations', 'n_present', 'occurrence_probability',
)
REQUIRED_TABLES = {
    'settlements', 'item_dictionary', 'item_carbon_stock', 'dwelling_resolved',
    'item_quantity_pmf', 'item_quantity_summary', *OUTPUT_TABLES,
}


@dataclass(frozen=True)
class OutputContext:
    """One validated input snapshot shared by the selected output modules."""

    groups: tuple
    items: tuple[dict, ...]
    quantities: dict
    stocks: dict[str, dict]
    category_counts: dict
    floor_areas: dict
    item_pmfs: tuple[dict, ...]
    item_summaries: tuple[dict, ...]
    floor_pmfs: tuple[dict, ...] = ()
    floor_summaries: tuple[dict, ...] = ()


@dataclass(frozen=True)
class OutputSpec:
    """Registration contract: a pure preparation function and its dependencies."""

    name: str
    tables: tuple[str, ...]
    stock_fields: tuple[str, ...]
    prepare: Callable[[OutputContext], dict[str, list[dict]]]
    needs_floor_area: bool = False
    method_version: str = '1'


def join_notes(*parts) -> str | None:
    return ' | '.join(dict.fromkeys(str(p) for p in parts if p)) or None


def _number(value, where: str, *, nullable: bool = False) -> float | None:
    if value is None and nullable:
        return None
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f'{where}: expected a finite, non-negative number.')
    return float(value)


def _count(value, where: str, *, positive: bool = False) -> int:
    if not isinstance(value, int) or value < (1 if positive else 0):
        raise ValueError(f'{where}: expected a {"positive" if positive else "non-negative"} integer.')
    return value


def _same_number(actual, expected, where: str) -> None:
    if expected is None:
        if actual is not None:
            raise ValueError(f'{where}: expected NULL for the supplied distribution.')
    elif actual is None or not math.isclose(
            _number(actual, where), expected, rel_tol=1e-12, abs_tol=1e-12):
        raise ValueError(f'{where}: stored summary disagrees with its PMF.')


def _check_statistics(row: dict, expected: dict, where: str) -> None:
    for name, value in expected.items():
        if name in ('n_observations', 'n_present'):
            if _count(row[name], f'{where}/{name}') != value:
                raise ValueError(f'{where}/{name}: stored sample size disagrees with its PMF.')
        else:
            _same_number(row[name], value, f'{where}/{name}')


def _check_probability(value, frequency: int, n: int, where: str) -> None:
    probability = _number(value, where)
    if probability > 1 or not math.isclose(probability, frequency / n,
                                           rel_tol=1e-12, abs_tol=1e-12):
        raise ValueError(f'{where}: probability must equal frequency / n_observations.')


def item_identity(summary: dict) -> dict:
    return {name: summary[name] for name in IDENTITY_FIELDS}


def scale_statistic(quantity: float | None, factor: float | None) -> float | None:
    """Scale an observed statistic without changing unknowns into absences.

    No observations/positive observations give NULL even for a zero factor.
    A known zero quantity contributes zero even if the coefficient is unknown.
    """
    if quantity is None:
        return None
    quantity = _number(quantity, 'Quantity statistic')
    if factor is not None:
        factor = _number(factor, 'Per-reference-unit property')
    if quantity == 0:
        return 0.0
    if factor is None:
        return None
    return _number(quantity * factor, 'Calculated output statistic')


def _load_category_counts(con: sqlite3.Connection, groups: tuple) -> dict:
    """Read only eligibility counts; these do not enter stock/energy arithmetic."""
    counts = {(group, category): 0 for group in groups for category in CATEGORIES}
    columns = ', '.join(f'SUM({ELIGIBILITY_FIELDS[c]}) AS {SAMPLE_FIELDS[c]}'
                        for c in CATEGORIES)
    population_rows = fetch_rows(con, f'SELECT settlement_code, {columns} '
                                 'FROM dwelling_resolved GROUP BY settlement_code')
    if not population_rows:
        raise ValueError('Resolved category population metadata is unavailable. '
                         'Run --type resolve_dwellings --apply and rebuild the inventory PMFs.')
    for row in population_rows:
        group = row['settlement_code']
        if group is None or group not in groups:
            raise ValueError('Resolved dwelling eligibility has an undefined settlement.')
        for category, field in SAMPLE_FIELDS.items():
            n = _count(row[field], f'{group}/{field}')
            counts[group, category] = n
            counts[None, category] += n
    return counts


def _item_key(row: dict, dictionary: dict, groups: tuple, table: str) -> tuple:
    group, name = row['settlement_code'], row['item_name']
    item = dictionary.get(name)
    if group not in groups or item is None:
        raise ValueError(f'{table}: undefined settlement or item {group!r}/{name!r}.')
    if (row['item_category'], row['reference_unit']) != (
            item['item_category'], item['reference_unit']):
        raise ValueError(f'{table}: category/reference-unit mismatch for {name}.')
    return group, name


def _load_quantities(con: sqlite3.Connection, groups: tuple, items: tuple,
                     category_counts: dict) -> tuple[dict, tuple, tuple]:
    dictionary = {row['item_name']: row for row in items}
    summaries = tuple(fetch_rows(con, 'SELECT * FROM item_quantity_summary '
                                'ORDER BY settlement_code, item_category, item_name'))
    pmfs = tuple(fetch_rows(con, 'SELECT * FROM item_quantity_pmf '
                           'ORDER BY settlement_code, item_category, item_name, quantity_value'))
    quantities = {}
    for row in summaries:
        key = _item_key(row, dictionary, groups, 'item_quantity_summary')
        if key in quantities:
            raise ValueError(f'Duplicate item summary for {key}; rebuild inventory PMFs.')
        quantities[key] = dict(row)
    expected = {(group, name) for group in groups for name in dictionary}
    if quantities.keys() != expected:
        raise ValueError('Item summary coverage is incomplete or stale. '
                         'Run --type inventory --apply before building dwelling outputs.')

    frequencies = {key: Counter() for key in expected}
    probability_sums = {key: [] for key in expected}
    for row in pmfs:
        key = _item_key(row, dictionary, groups, 'item_quantity_pmf')
        where = f'item PMF {key}'
        q = _number(row['quantity_value'], where)
        n = _count(row['n_observations'], f'{where}/n_observations', positive=True)
        frequency = _count(row['item_frequency'], f'{where}/item_frequency', positive=True)
        if n != quantities[key]['n_observations'] or frequency > n:
            raise ValueError(f'{where}: inconsistent PMF sample size/frequency.')
        if q in frequencies[key]:
            raise ValueError(f'{where}: duplicate PMF support value {q}.')
        _check_probability(row['item_probability'], frequency, n, where)
        frequencies[key][q] = frequency
        probability_sums[key].append(row['item_probability'])

    for key, summary in quantities.items():
        where = f'item summary {key}'
        distribution = frequencies[key]
        _check_statistics(summary, item_statistics(distribution), where)
        if summary['n_observations'] > category_counts[key[0], summary['item_category']]:
            raise ValueError(f'{where}: item sample size exceeds its eligible category population.')
        if distribution and not math.isclose(math.fsum(probability_sums[key]), 1.0,
                                              rel_tol=0, abs_tol=1e-10):
            raise ValueError(f'{where}: PMF probabilities do not sum to one.')
        positive = Counter({q: f for q, f in distribution.items() if q > 0})
        summary.update({f'quantity_{name}_if_present': inverse_cdf(positive, p) if positive else None
                        for name, p in QUANTILES.items()})

    # The pooled PMF is the sum of settlement frequencies, not an average of
    # settlement means or probabilities. Verify the stored pooled input.
    for name in dictionary:
        combined = Counter()
        for group in groups:
            if group is not None:
                combined.update(frequencies[group, name])
        if combined != frequencies[None, name]:
            raise ValueError(f'{name}: pooled item PMF disagrees with settlement frequencies.')
    return quantities, pmfs, summaries


def _load_floor_areas(con: sqlite3.Connection, groups: tuple) -> tuple[dict, tuple, tuple]:
    summaries = tuple(fetch_rows(con, "SELECT * FROM dwelling_geometry_summary "
                                "WHERE geometry_parameter='area_floor_m2' ORDER BY settlement_code"))
    pmfs = tuple(fetch_rows(con, "SELECT * FROM dwelling_geometry_pmf "
                           "WHERE geometry_parameter='area_floor_m2' "
                           "ORDER BY settlement_code, value_min, value_max"))
    by_group = {}
    for row in summaries:
        group = row['settlement_code']
        if group not in groups or row['reference_unit'] != 'm2':
            raise ValueError('Floor-area summary has an undefined group or incorrect reference unit.')
        if group in by_group:
            raise ValueError(f'Duplicate floor-area summary for {group!r}.')
        by_group[group] = row
    if by_group.keys() != set(groups):
        raise ValueError('Floor-area summary coverage is incomplete. '
                         'Run --type inventory --apply before building fuel load.')

    frequencies = {group: Counter() for group in groups}
    probability_sums = {group: [] for group in groups}
    for row in pmfs:
        group = row['settlement_code']
        if group not in groups or row['reference_unit'] != 'm2':
            raise ValueError('Floor-area PMF has an undefined group or incorrect reference unit.')
        where = f'floor-area PMF {group!r}'
        lower = _number(row['value_min'], where)
        upper = _number(row['value_max'], where)
        if lower <= 0 or lower != upper:
            raise ValueError(f'{where}: expected exact, positive floor areas.')
        bounds = lower, upper
        n = _count(row['n_observations'], f'{where}/n_observations', positive=True)
        frequency = _count(row['frequency'], f'{where}/frequency', positive=True)
        if n != by_group[group]['n_observations'] or frequency > n:
            raise ValueError(f'{where}: inconsistent sample size/frequency.')
        if bounds in frequencies[group]:
            raise ValueError(f'{where}: duplicate PMF support value.')
        _check_probability(row['probability'], frequency, n, where)
        frequencies[group][bounds] = frequency
        probability_sums[group].append(row['probability'])

    areas = {}
    combined = Counter()
    for group in groups:
        summary, distribution = by_group[group], frequencies[group]
        _check_statistics(summary, geometry_statistics(distribution), f'floor-area summary {group!r}')
        if distribution and not math.isclose(math.fsum(probability_sums[group]), 1.0,
                                              rel_tol=0, abs_tol=1e-10):
            raise ValueError(f'Floor-area PMF probabilities do not sum to one for {group!r}.')
        areas[group] = {
            'n_floor_area': summary['n_observations'],
            'representative_floor_area_m2': summary['value_mean_min'],
        }
        if group is not None:
            combined.update(distribution)
    if combined != frequencies[None]:
        raise ValueError('Pooled floor-area PMF disagrees with settlement frequencies.')
    return areas, pmfs, summaries


def load_output_context(con: sqlite3.Connection, specs: tuple[OutputSpec, ...]) -> OutputContext:
    """Validate complete PMF snapshots and the inputs actually used by a run."""
    version = con.execute('PRAGMA user_version').fetchone()[0]
    if SCHEMA_VERSION < 8 or version != SCHEMA_VERSION:
        raise ValueError(f'Expected the current IS schema v{max(8, SCHEMA_VERSION)}; found v{version}. '
                         'Install/run the updated IS database initializer first.')
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    needs_area = any(spec.needs_floor_area for spec in specs)
    required = REQUIRED_TABLES | ({'dwelling_geometry_pmf', 'dwelling_geometry_summary'} if needs_area else set())
    missing = required - tables
    if missing:
        raise ValueError('Required inventory tables missing: ' + ', '.join(sorted(missing)))
    settlements = [r[0] for r in con.execute('SELECT settlement_code FROM settlements ORDER BY settlement_code')]
    groups = tuple([*settlements, None])
    items = tuple(fetch_rows(con, 'SELECT item_name, type AS item_category, reference_unit '
                             'FROM item_dictionary ORDER BY type, item_name'))
    if not settlements or not items:
        raise ValueError('Ingest and resolve the inventory, then build its PMFs before this stage.')
    if any(row['item_category'] not in CATEGORIES for row in items):
        raise ValueError('Item dictionary contains an unsupported inventory category.')
    category_counts = _load_category_counts(con, groups)
    quantities, item_pmfs, item_summaries = _load_quantities(con, groups, items, category_counts)

    stocks = {row['item_name']: row for row in
              fetch_rows(con, 'SELECT * FROM item_carbon_stock ORDER BY item_name')}
    if stocks.keys() != {item['item_name'] for item in items}:
        raise ValueError('Resolved item-property coverage is incomplete or stale. '
                         'Run --type resolve_items --apply and rebuild the downstream inventory PMFs.')
    numeric_fields = tuple(dict.fromkeys(field for spec in specs for field in spec.stock_fields))
    for item in items:
        row = stocks[item['item_name']]
        if (row['type'], row['reference_unit']) != (item['item_category'], item['reference_unit']):
            raise ValueError(f'{item["item_name"]}: resolved property category/reference-unit mismatch.')
        for field in numeric_fields:
            _number(row[field], f'{item["item_name"]}/{field}', nullable=True)
    areas, floor_pmfs, floor_summaries = _load_floor_areas(con, groups) if needs_area else ({}, (), ())
    return OutputContext(groups, items, quantities, stocks, category_counts, areas,
                         item_pmfs, item_summaries, floor_pmfs, floor_summaries)


def aggregate_expected_rows(context: OutputContext, detail_rows: list[dict],
                            value_fields: tuple[str, ...]) -> list[dict]:
    """Sum expectations component by component, preserving independent samples.

    No quartiles are summed. A missing required item contribution makes that
    component unknown; no-observation categories do not supply invented zeros.
    """
    by_key = {(row['settlement_code'], row['item_name']): row for row in detail_rows}
    if len(by_key) != len(detail_rows) or by_key.keys() != context.quantities.keys():
        raise ValueError('Output module did not prepare exactly one row per item summary.')
    rows = []
    for group in context.groups:
        for scope in SCOPES:
            categories = CATEGORIES if scope == 'whole_dwelling' else (scope,)
            selected = [by_key[group, item['item_name']] for item in context.items
                        if item['item_category'] in categories]
            sample_counts = [context.category_counts[group, category] for category in categories]
            observed = sum(sample_counts) > 0
            population_complete = all(n > 0 for n in sample_counts)
            values = {}
            for field in value_fields:
                contributions = [row[field] for row in selected]
                values[field] = (
                    _number(math.fsum(contributions), f'{group!r}/{scope}/{field}')
                    if population_complete and all(value is not None for value in contributions)
                    else None
                )
            status = ('no_observations' if not observed else
                      'complete' if all(value is not None for value in values.values()) else 'incomplete')
            notes = []
            if scope == 'whole_dwelling':
                notes.append('Composite representative dwelling; category populations remain independent.')
            if not observed:
                notes.append('No eligible observations for this scope.')
            elif not population_complete:
                notes.append('At least one required category has no eligible observations; total unknown.')
            elif status == 'incomplete':
                notes.append('At least one required item contribution is unknown; affected totals remain NULL.')
            if any(row['n_observations'] != context.category_counts[group, row['item_category']]
                   for row in selected):
                notes.append('Item-specific PMF sample sizes differ from category eligibility; see item rows.')
            rows.append({
                'settlement_code': group, 'inventory_scope': scope,
                **{field: context.category_counts[group, category] if category in categories else None
                   for category, field in SAMPLE_FIELDS.items()},
                'n_items_expected': len(selected),
                'n_items_resolved': sum(row['result_status'] == 'complete' for row in selected),
                **values, 'result_status': status, 'notes': join_notes(*notes),
            })
    return rows


def input_signature(context: OutputContext, spec: OutputSpec) -> str:
    """Hash the actual relevant input values and provenance, not run timestamps."""
    stock_fields = ('item_name', 'type', 'reference_unit', *spec.stock_fields,
                    'source_id', 'resolution_source_id', 'resolution_method', 'resolution_notes')
    payload = {
        'output_type': spec.name, 'method_version': spec.method_version,
        'schema_version': SCHEMA_VERSION, 'items': context.items,
        'item_summaries': context.item_summaries, 'item_pmfs': context.item_pmfs,
        'category_populations': [
            {'settlement_code': group, 'item_category': category,
             'n_eligible': context.category_counts[group, category]}
            for group in context.groups for category in CATEGORIES
        ],
        'item_properties': [{field: context.stocks[item['item_name']][field] for field in stock_fields}
                            for item in context.items],
    }
    if spec.needs_floor_area:
        payload.update(floor_summaries=context.floor_summaries, floor_pmfs=context.floor_pmfs)
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                         allow_nan=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()
