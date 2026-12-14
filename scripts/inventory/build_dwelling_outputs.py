"""Build selected intermediate dwelling outputs from one validated PMF snapshot.

This is the common runner and registration point. Each output module owns its
calculations and table definitions in OUTPUT_SPEC. Registering a new module here
also exposes its name through the existing scripts.model command-line dispatcher.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from scripts.db_lock import acquire_lock, release_lock
from scripts.ingest_utils import db_connect, insert_rows
from scripts.inventory.dwelling_outputs import input_signature, load_output_context
from scripts.inventory.build_dwelling_carbon_stock import OUTPUT_SPEC as CARBON_STOCK
from scripts.inventory.build_dwelling_fuel_load import OUTPUT_SPEC as FUEL_LOAD


# Each module declares its own dependencies and target tables. The CLI derives
# its output-type choices from this registry, so it needs no per-metric branches.
OUTPUT_BUILDERS = {
    spec.name: spec for spec in (CARBON_STOCK, FUEL_LOAD)
}


def build_dwelling_outputs(db_path: str | Path, *, outputs=None, apply: bool = False) -> dict:
    """Preview or atomically replace the selected output families.

    outputs=None selects every registered output. A name or sequence of names
    selects a subset. A single-family build preserves every other family.
    Preview uses a read-only connection, does not create a lock and writes no
    database records. Applied runs retain the existing SF/IS lock and transaction
    conventions. All selected outputs are prepared before any table is cleared.
    """
    names = tuple(OUTPUT_BUILDERS) if outputs is None else (
        (outputs,) if isinstance(outputs, str) else tuple(outputs))
    if not names or len(set(names)) != len(names):
        raise ValueError('Select at least one output type, without duplicate names.')
    unknown = set(names) - OUTPUT_BUILDERS.keys()
    if unknown:
        raise ValueError('Unknown dwelling output type: ' + ', '.join(sorted(unknown)))
    specs = tuple(OUTPUT_BUILDERS[name] for name in names)
    target_tables = [table for spec in specs for table in spec.tables]
    if len(set(target_tables)) != len(target_tables):
        raise ValueError('Registered output types must own separate target tables.')

    db_path = Path(db_path)
    lock = None
    try:
        if apply:
            lock = acquire_lock(db_path, purpose='Build IS dwelling outputs: ' + ', '.join(names))
        con = db_connect(db_path, read_only=not apply)
        try:
            con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
            context = load_output_context(con, specs)
            build_id = uuid4().hex
            timestamp = datetime.now(timezone.utc).isoformat()
            prepared = {}
            summary = {
                'output_types': ', '.join(names),
                'build_id': build_id,
                'settlement_groups_including_pooled': len(context.groups),
                'items_per_group': len(context.items),
            }
            for spec in specs:
                tables = spec.prepare(context)
                if set(tables) != set(spec.tables):
                    raise ValueError(f'{spec.name}: prepared tables differ from its registered targets.')
                signature = input_signature(context, spec)
                summary[f'{spec.name}_input_signature'] = signature
                for table in spec.tables:
                    rows = [{**row, 'build_id': build_id, 'created_at_utc': timestamp,
                             'input_signature': signature} for row in tables[table]]
                    prepared[table] = rows
                    summary[f'{table}_rows_prepared'] = len(rows)
                    summary[f'{table}_rows_written'] = 0
                    summary[f'{table}_rows_replaced'] = 0
                    counts = Counter(row['result_status'] for row in rows)
                    summary[f'{table}_statuses'] = {
                        status: counts[status] for status in ('complete', 'incomplete', 'no_observations')
                    }
                    for row in rows:
                        if row.get('inventory_scope') == 'whole_dwelling' and row['settlement_code'] is None:
                            summary[f'pooled_{spec.name}'] = {
                                key: value for key, value in row.items()
                                if key not in ('settlement_code', 'inventory_scope', 'build_id',
                                               'created_at_utc', 'input_signature', 'notes')
                            }
            if apply:
                for table, rows in prepared.items():
                    summary[f'{table}_rows_replaced'] = con.execute(
                        f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                    con.execute(f'DELETE FROM {table}')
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
