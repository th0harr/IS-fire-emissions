"""Build empirical IS item quantities and dwelling geometry distributions.

Adapt the SF distribution builder's full-rebuild and database-lock conventions
to dwelling-linked IS quantities. Resolved inventory is the sole quantity
source: fuel reconciliation, geometry assumptions and material proxies belong
to the upstream resolvers, not to this statistical stage.

For each settlement and the pooled survey, build the four existing v7 tables:
    item_quantity_pmf, item_quantity_summary,
    dwelling_geometry_pmf, dwelling_geometry_summary.

Item populations use independent category eligibility. Geometry parameters use
their own valid observations. PMFs retain observed values in their original
units, including valid absence zeros; there is no fixed count support, binning,
rounding of support values, smoothing or fitted distribution.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math
from pathlib import Path
import sqlite3

from scripts.db_lock import acquire_lock, release_lock
from scripts.ingest_utils import db_connect, insert_rows
from scripts.inventory.init_IS_inventory_db import SCHEMA_VERSION
from scripts.inventory.statistical_outputs import (
    STATISTICAL_TABLES, invalidate_statistical_results,
)


# Existing schema names and fixed statistical conventions. Adjustable inventory
# assumptions remain in the resolution workbook/database and are not repeated.
ELIGIBILITY_FIELDS = {
    'item_fixed': 'eligible_fixed',
    'item_movable': 'eligible_movable',
    'item_fuel': 'eligible_fuel',
}
GEOMETRY_UNITS = {
    'area_floor_m2': 'm2',
    'wall_ext_area_m2': 'm2',
    'wall_int_area_m2': 'm2',
    'partition_count': 'count',
}
PARTITION_CATEGORIES = {(0, 0), (1, 1), (2, 2), (3, 4), (5, 5), (6, 6)}
QUANTILES = {'q25': 0.25, 'median': 0.5, 'q75': 0.75}
REQUIRED_TABLES = {
    'settlements', 'item_dictionary', 'dwelling_observations',
    'dwelling_resolved', 'dwelling_inventory_resolved',
    'dwelling_rule_assignments', 'dwelling_resolution_rules',
    *STATISTICAL_TABLES,
}
ITEM_STATISTICS = (
    'occurrence_probability', 'quantity_mean', 'quantity_mean_if_present',
    'quantity_mode', 'quantity_mode_if_present', 'quantity_q25',
    'quantity_median', 'quantity_q75', 'quantity_max',
)
GEOMETRY_STATISTICS = ('mean', 'mode', 'q25', 'median', 'q75', 'max')


# -----------------------------------------------------------------------------
# Shared empirical calculations
# -----------------------------------------------------------------------------

def nonnegative_number(value, where: str) -> float:
    """Reject invalid resolved numbers instead of turning them into absence."""
    if value is None or not isinstance(value, (int, float)):
        raise ValueError(f'{where}: expected a resolved numerical quantity.')
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f'{where}: quantity must be finite and non-negative.')
    return value


def inverse_cdf(frequencies: Counter, probability: float):
    """Smallest observed value whose cumulative frequency reaches p*n.

    The quartiles are inverse empirical CDF values, not interpolated values.
    Tuple support is ordered by the lower then upper bound; the allowed
    partition categories are non-overlapping and therefore have a fixed order.
    """
    rank = math.ceil(probability * sum(frequencies.values()))
    cumulative = 0
    for value, frequency in sorted(frequencies.items()):
        cumulative += frequency
        if cumulative >= rank:
            return value
    raise ValueError('Cannot calculate a quantile from an empty distribution.')


def empirical_mode(frequencies: Counter, *, positive_only: bool = False):
    """Smallest tied mode, with the agreed exception for unique positives."""
    if not frequencies:
        return None
    highest = max(frequencies.values())
    if positive_only and len(frequencies) > 1 and highest == 1:
        # Several distinct positive quantities all occurring once give no
        # informative conditional mode. One observed positive value is valid.
        return None
    return min(value for value, frequency in frequencies.items() if frequency == highest)


def item_statistics(frequencies: Counter) -> dict:
    """Summarise a complete dwelling/item population, including valid zeros."""
    n = sum(frequencies.values())
    positive = Counter({q: f for q, f in frequencies.items() if q > 0})
    n_present = sum(positive.values())
    result = dict(n_observations=n, n_present=n_present,
                  **dict.fromkeys(ITEM_STATISTICS))
    if not n:
        return result
    # Equivalent to sum(q * probability), using integer frequencies to avoid
    # accumulating probability round-off. Positive-only means use their own n.
    total = math.fsum(q * f for q, f in sorted(frequencies.items()))
    result.update(occurrence_probability=n_present / n,
                  quantity_mean=total / n,
                  quantity_mean_if_present=total / n_present if n_present else None,
                  quantity_mode=empirical_mode(frequencies),
                  quantity_mode_if_present=empirical_mode(positive, positive_only=True),
                  quantity_max=max(frequencies))
    result.update({f'quantity_{name}': inverse_cdf(frequencies, p)
                   for name, p in QUANTILES.items()})
    return result


def geometry_statistics(frequencies: Counter) -> dict:
    """Retain bounds for ambiguous partitions and equal bounds for exact areas.

    The mode is the most frequent recorded category, not an invented exact
    partition count. Quantiles select one ordered empirical category; mean
    bounds average its endpoints without assigning a split to (3, 4).
    """
    n = sum(frequencies.values())
    result = {'n_observations': n}
    result.update({f'value_{name}_{end}': None
                   for name in GEOMETRY_STATISTICS for end in ('min', 'max')})
    if not n:
        return result
    pairs = {
        'mean': tuple(math.fsum(bounds[i] * f for bounds, f in sorted(frequencies.items())) / n
                      for i in (0, 1)),
        'mode': empirical_mode(frequencies),
        'max': max(frequencies),
        **{name: inverse_cdf(frequencies, p) for name, p in QUANTILES.items()},
    }
    for name, (lower, upper) in pairs.items():
        result[f'value_{name}_min'] = lower
        result[f'value_{name}_max'] = upper
    return result


# -----------------------------------------------------------------------------
# Source validation and dwelling/item aggregation
# -----------------------------------------------------------------------------

def fetch_rows(con: sqlite3.Connection, sql: str) -> list[dict]:
    cursor = con.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor]


def load_inputs(con: sqlite3.Connection) -> tuple[list[str], list[dict], list[dict], list[dict], set[int]]:
    """Require a complete resolved snapshot before treating absence as zero."""
    version = con.execute('PRAGMA user_version').fetchone()[0]
    if version != SCHEMA_VERSION:
        raise ValueError(f'Expected schema v{SCHEMA_VERSION}; found v{version}. '
                         'Run the existing IS database initializer first.')
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = REQUIRED_TABLES - tables
    if missing:
        raise ValueError('Required inventory tables missing: ' + ', '.join(sorted(missing)))

    settlements = [r[0] for r in con.execute('SELECT settlement_code FROM settlements ORDER BY settlement_code')]
    # Dictionary.type is the established vocabulary field. All downstream
    # tables use item_category; keep that name after this one explicit alias.
    items = fetch_rows(con, 'SELECT item_name, type AS item_category, reference_unit '
                           'FROM item_dictionary ORDER BY type, item_name')
    dwellings = fetch_rows(con, 'SELECT * FROM dwelling_resolved ORDER BY dwelling_id')
    observations = {r[0] for r in con.execute('SELECT dwelling_id FROM dwelling_observations')}
    if not items or not observations:
        raise ValueError('Ingest the item dictionary and dwelling survey before building inventory statistics.')
    if {r['dwelling_id'] for r in dwellings} != observations:
        raise ValueError('Resolved dwelling coverage is incomplete. Run --type resolve_dwellings --apply first.')
    if any(r['settlement_code'] not in settlements for r in dwellings):
        raise ValueError('A resolved dwelling has an undefined settlement.')
    if any(r['item_category'] not in ELIGIBILITY_FIELDS for r in items):
        raise ValueError('Item dictionary contains an unsupported inventory category.')

    inventory = fetch_rows(con, 'SELECT * FROM dwelling_inventory_resolved ORDER BY inventory_id')
    # The resolver can intentionally emit no fuel rows (e.g. electricity-only
    # dwellings). Category eligibility, not the presence of contribution rows,
    # determines whether missing items supply statistical absence zeros.
    # Use all assignments, not only the principal rule_id on a contribution.
    # Whole-dwelling flags are propagated to every contribution and must not be
    # used for this decision. Model overrides do not make a bad quantity valid.
    excluded_ids = {r[0] for r in con.execute('''
        SELECT DISTINCT a.inventory_id
        FROM dwelling_rule_assignments AS a
        JOIN dwelling_resolution_rules AS r ON r.rule_id = a.rule_id
        WHERE a.inventory_id IS NOT NULL
          AND r.exclusion_scope = 'item' AND r.exclude_from_model_default = 1
    ''')}
    return settlements, items, dwellings, inventory, excluded_ids


def aggregate_item_quantities(items: list[dict], dwellings: list[dict], inventory: list[dict],
                             excluded_ids: set[int]) -> tuple[dict, set, dict]:
    """Sum repeated roles within a dwelling before estimating any frequencies.

    If one contribution is excluded or has unknown quantity, its entire
    dwelling/item total is unobserved. Keeping the other roles would create an
    incomplete total; inserting zero would fabricate an absence. Other items
    in the eligible category retain their observations.
    """
    dictionary = {r['item_name']: r for r in items}
    by_dwelling = {r['dwelling_id']: r for r in dwellings}
    parts = defaultdict(list)
    exclusions = {'item_scope_rule': set(), 'missing_quantity': set()}
    for row in inventory:
        d = by_dwelling.get(row['dwelling_id'])
        category = row['item_category']
        if d is None or category not in ELIGIBILITY_FIELDS:
            raise ValueError('Resolved contribution has an unknown dwelling or category.')
        if not d[ELIGIBILITY_FIELDS[category]]:
            continue
        name, quantity = row['item_name'], row['quantity']
        where = f'{d["case_id"]}, {row["inventory_role"]}'
        if name is None:
            # An unidentified positive/unknown quantity cannot be allocated to
            # a dictionary item. Resolver category eligibility must handle it.
            if quantity is None or nonnegative_number(quantity, where) != 0:
                raise ValueError(f'{where}: eligible {category} contains an unresolved item. '
                                 'Rerun/check the dwelling resolver and category eligibility.')
            continue
        item = dictionary.get(name)
        if item is None or item['item_category'] != category or item['reference_unit'] != row['reference_unit']:
            raise ValueError(f'{where}: {name} disagrees with its dictionary category/reference unit.')
        key = (row['dwelling_id'], name)
        if row['inventory_id'] in excluded_ids:
            exclusions['item_scope_rule'].add(key)
        if quantity is None:
            exclusions['missing_quantity'].add(key)
        else:
            parts[key].append(nonnegative_number(quantity, where))

    excluded = set().union(*exclusions.values())
    totals = {key: nonnegative_number(math.fsum(values), f'dwelling/item {key}')
              for key, values in parts.items() if key not in excluded}
    return totals, excluded, {reason: len(keys) for reason, keys in exclusions.items()}


def geometry_values(dwelling: dict) -> dict[str, tuple]:
    """Select each usable geometry independently of whole-category eligibility."""
    values = {}
    lower, upper = dwelling['partition_count_min'], dwelling['partition_count_max']
    if (lower is None) != (upper is None):
        raise ValueError(f'{dwelling["case_id"]}: incomplete partition bounds.')
    if lower is not None:
        if (lower, upper) not in PARTITION_CATEGORIES:
            raise ValueError(f'{dwelling["case_id"]}: unsupported partition category {(lower, upper)}.')
        values['partition_count'] = (lower, upper)
    for parameter in ('area_floor_m2', 'wall_ext_area_m2', 'wall_int_area_m2'):
        value = dwelling[parameter]
        if value is None:
            continue
        value = nonnegative_number(value, f'{dwelling["case_id"]}, {parameter}')
        # Missing raw areas have zero resolved quantities. For internal walls,
        # a known zero-partition category independently supports a valid zero,
        # including BL6-0425 whose exterior geometry is incomplete.
        known_zero = parameter == 'wall_int_area_m2' and (lower, upper) == (0, 0)
        if value > 0 or known_zero:
            values[parameter] = (value, value)
    return values


# -----------------------------------------------------------------------------
# Prepare the four tables from one consistent resolved snapshot
# -----------------------------------------------------------------------------

def prepare_inventory_distributions(con: sqlite3.Connection) -> tuple[dict, dict]:
    settlements, items, dwellings, inventory, excluded_ids = load_inputs(con)
    totals, excluded, exclusion_counts = aggregate_item_quantities(items, dwellings, inventory, excluded_ids)
    populations = {(s, category): [] for s in settlements for category in ELIGIBILITY_FIELDS}
    for d in dwellings:
        for category, field in ELIGIBILITY_FIELDS.items():
            if d[field]:
                populations[d['settlement_code'], category].append(d['dwelling_id'])

    outputs = {table: [] for table in STATISTICAL_TABLES}
    item_pmfs, item_summaries = outputs['item_quantity_pmf'], outputs['item_quantity_summary']
    for item in items:
        name, category = item['item_name'], item['item_category']
        by_settlement = {}
        pooled = Counter()
        for settlement in settlements:
            # Every applicable dictionary item is evaluated for every eligible
            # dwelling. A missing item row is a zero only in this valid pool.
            frequencies = Counter(totals.get((dwelling_id, name), 0.0)
                                  for dwelling_id in populations[settlement, category]
                                  if (dwelling_id, name) not in excluded)
            by_settlement[settlement] = frequencies
            pooled.update(frequencies)
        # Pool frequencies and their denominators, never settlement probabilities.
        by_settlement[None] = pooled
        for settlement, frequencies in by_settlement.items():
            identity = dict(settlement_code=settlement, **item)
            statistics = item_statistics(frequencies)
            item_summaries.append({**identity, **statistics})
            n = statistics['n_observations']
            for quantity, frequency in sorted(frequencies.items()):
                item_pmfs.append({**identity, 'quantity_value': quantity,
                                  'item_frequency': frequency, 'item_probability': frequency / n,
                                  'n_observations': n})

    geometry = {(s, parameter): Counter() for s in settlements for parameter in GEOMETRY_UNITS}
    for dwelling in dwellings:
        for parameter, bounds in geometry_values(dwelling).items():
            geometry[dwelling['settlement_code'], parameter][bounds] += 1
    geometry_pmfs = outputs['dwelling_geometry_pmf']
    geometry_summaries = outputs['dwelling_geometry_summary']
    for parameter, unit in GEOMETRY_UNITS.items():
        by_settlement = {s: geometry[s, parameter] for s in settlements}
        pooled = Counter()
        for frequencies in by_settlement.values():
            pooled.update(frequencies)
        by_settlement[None] = pooled
        for settlement, frequencies in by_settlement.items():
            identity = dict(settlement_code=settlement, geometry_parameter=parameter, reference_unit=unit)
            statistics = geometry_statistics(frequencies)
            geometry_summaries.append({**identity, **statistics})
            n = statistics['n_observations']
            for (lower, upper), frequency in sorted(frequencies.items()):
                geometry_pmfs.append({**identity, 'value_min': lower, 'value_max': upper,
                                      'frequency': frequency, 'probability': frequency / n,
                                      'n_observations': n})

    summary = dict(
        dwellings_processed=len(dwellings), settlements_processed=len(settlements), items_processed=len(items),
        **{field: sum(d[field] for d in dwellings) for field in ELIGIBILITY_FIELDS.values()},
        eligible_by_settlement={s: {category: len(populations[s, category]) for category in ELIGIBILITY_FIELDS}
                                for s in settlements},
        dwelling_item_observations_excluded=len(excluded), exclusion_reason_counts=exclusion_counts,
        geometry_observations={r['geometry_parameter']: r['n_observations']
                               for r in geometry_summaries if r['settlement_code'] is None},
    )
    for table, rows in outputs.items():
        summary[f'{table}_rows_prepared'] = len(rows)
        summary[f'{table}_rows_written'] = 0
    summary['statistical_rows_replaced'] = 0
    return outputs, summary


def build_inventory_distributions(db_path: str | Path, *, apply: bool = False) -> dict:
    """Preview or atomically replace all statistical outputs in schema v7.

    Match the IS resolver conventions: a read-only transaction for previews;
    the existing cooperative lock plus BEGIN IMMEDIATE for applied runs. The
    transaction covers preparation, deletion and all four inserts, so failed
    writes restore the previous complete statistical snapshot.
    """
    db_path = Path(db_path)
    lock = None
    try:
        if apply:
            lock = acquire_lock(db_path, purpose='Build IS inventory distributions')
        con = db_connect(db_path, read_only=not apply)
        try:
            con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
            outputs, summary = prepare_inventory_distributions(con)
            if apply:
                summary['statistical_rows_replaced'] = invalidate_statistical_results(con)
                for table, rows in outputs.items():
                    insert_rows(con, table, rows)
                    summary[f'{table}_rows_written'] = len(rows)
                con.commit()
            else:
                con.rollback()
            return summary
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    finally:
        if lock is not None:
            release_lock(lock)
