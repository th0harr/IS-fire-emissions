"""Parse, validate and stage the canonical inventory resolution workbook.

No numerical resolution is performed here. The rule table preserves the input
basis and fractions for the subsequent item-property resolver.
"""
from __future__ import annotations

from collections import defaultdict
import math
from pathlib import Path
import sqlite3

from scripts.ingest_utils import (
    WorkbookInput, IngestLogEntry, activate_source, active_source, insert_rows,
    key_set, number, record_ingest_run, text_value, utc_now_iso,
)
from scripts.inventory.dwelling_resolution import invalidate_dwelling_results

EXPECTED_FILENAME = 'IS_inventory_resolution.xlsx'
SOURCE_TYPE = 'resolution'


def invalidate_item_results(con: sqlite3.Connection) -> int:
    """Delete dependent calculations before replacing their input references."""
    # Vocabulary, item rules and resolved item properties feed the dwelling
    # snapshot, which in turn feeds all item and geometry statistics.
    n = invalidate_dwelling_results(con)
    n += con.execute('DELETE FROM item_components_resolved').rowcount
    return n + con.execute('DELETE FROM item_carbon_stock').rowcount


def validate_rules(rows: list[dict], item_names: set[str], material_names: set[str], warning_codes: set[str]) -> None:
    """Check rule coverage, consistent bases, fractions and dependency cycles."""
    groups = defaultdict(list)
    keys = set()
    for row in rows:
        target, kind, proxy = (row[k] for k in ('item_name', 'proxy_type', 'proxy_name'))
        key = (target, kind, proxy)
        if key in keys:
            raise ValueError(f'Duplicate resolution contribution: {key}')
        keys.add(key)
        if target not in item_names:
            raise ValueError(f'Resolution target not in item dictionary: {target}')
        if kind not in ('item', 'material'):
            raise ValueError(f'{target}: unsupported proxy_type {kind!r}')
        if proxy not in (item_names if kind == 'item' else material_names):
            raise ValueError(f'{target}: undefined {kind} proxy {proxy!r}')
        if kind == 'item' and target == proxy:
            raise ValueError(f'{target}: self-referencing resolution rule')
        if row['split_basis'] not in ('mass', 'calorific', 'volume', 'item'):
            raise ValueError(f'{target}: invalid split_basis {row["split_basis"]!r}')
        number(row['split_fraction'], f'{target}: split_fraction', required=True, minimum=0, maximum=1)
        if row['warning_code'] is not None and row['warning_code'] not in warning_codes:
            raise ValueError(f'{target}: undefined warning_code {row["warning_code"]!r}')
        groups[target].append(row)
    for target, group in groups.items():
        if len({r['split_basis'] for r in group}) != 1:
            raise ValueError(f'{target}: mixed split bases')
        if not math.isclose(sum(r['split_fraction'] for r in group), 1, rel_tol=0, abs_tol=1e-6):
            raise ValueError(f'{target}: resolution split fractions must sum to one')
    # Check item-proxy dependencies, including indirect cycles.
    visiting, done = set(), set()
    def visit(target):
        if target in visiting:
            raise ValueError(f'Circular item-resolution dependency at {target}')
        if target in done:
            return
        visiting.add(target)
        for row in groups.get(target, []):
            if row['proxy_type'] == 'item' and row['split_fraction'] > 0:
                visit(row['proxy_name'])
        visiting.remove(target)
        done.add(target)
    for target in groups:
        visit(target)


def read_rules(workbook: WorkbookInput) -> list[dict]:
    required = ('item_name', 'proxy_type', 'proxy_name', 'split_basis', 'split_fraction')
    optional = ('source', 'notes', 'warning_code')
    rows = []
    for rownum, raw in workbook.rows('item_resolution', required, optional):
        where = f'item_resolution row {rownum}'
        row = {key: text_value(raw[key], f'{where}: {key}', required=True) for key in required[:-1]}
        row['split_fraction'] = number(raw['split_fraction'], f'{where}: split_fraction', required=True, minimum=0, maximum=1)
        row.update({key: text_value(raw[key], f'{where}: {key}') for key in optional})
        row.update(source_id=workbook.source_id, source_row=rownum)
        rows.append(row)
    return rows


def ingest_item_resolution(con: sqlite3.Connection, workbook: WorkbookInput, path: Path) -> dict:
    """Replace the rule snapshot inside the caller's transaction."""
    started = utc_now_iso()
    if active_source(con, 'vocab') is None:
        raise ValueError('Ingest the vocabulary workbook before resolution rules.')
    rows = read_rules(workbook)
    validate_rules(rows, key_set(con, 'item_dictionary', 'item_name'), key_set(con, 'materials', 'material_name'),
                   key_set(con, 'warning_definitions', 'warning_code'))
    invalidated = invalidate_item_results(con)
    deleted = con.execute('DELETE FROM item_resolution_rules').rowcount
    activate_source(con, workbook.source_id, SOURCE_TYPE, path, 'Inventory item resolution rules')
    insert_rows(con, 'item_resolution_rules', rows)
    record_ingest_run(con, IngestLogEntry(
        source_id=workbook.source_id, data_source_type=SOURCE_TYPE,
        action='ingest', status='success',
        message=f'Replaced resolution rules; {invalidated} derived rows invalidated.',
        started_utc=started, finished_utc=utc_now_iso(),
        rows_inserted=len(rows), rows_deleted=deleted + invalidated,
    ))
    reserved = sum(r['split_basis'] in ('volume', 'item') for r in rows)
    summary = {'item_resolution_rules': len(rows), 'items_with_rules': len({r['item_name'] for r in rows}),
               'rows_deleted': deleted, 'derived_rows_invalidated': invalidated,
               'reserved_basis_rules': reserved}
    if reserved:
        summary['note'] = 'Volume/item rules are staged; numerical resolution is reserved for future implementation.'
    return summary
