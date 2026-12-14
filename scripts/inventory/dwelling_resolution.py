"""Stage IS dwelling resolution rules and parameters, without applying them.

The Excel rule sheets share a parent table keyed by rule_id. Each rule has
one corresponding detail row. Geometry assumptions, mapping definitions,
warning definitions and literature are staged in their existing tables.
"""
from pathlib import Path
import sqlite3

from scripts.ingest_utils import (
    WorkbookInput, IngestLogEntry, activate_source, active_source,
    insert_rows, key_set, number, record_ingest_run, text_value, utc_now_iso,
)
from scripts.inventory.statistical_outputs import invalidate_statistical_results

EXPECTED_FILENAME = 'IS_dwelling_resolutions.xlsx'
SOURCE_TYPE = 'dwelling_resolution'

# Keep sheet-to-table associations visible. Workbook sheet names are unchanged.
RULE_SHEETS = {
    'geometry_resolution': ('geometry', 'dwelling_geometry_rules', ('survey_field',)),
    'inventory_resolution': ('inventory', 'dwelling_inventory_rules', ('survey_field', 'proxy_item_name')),
    'fuel_resolution': ('fuel', 'dwelling_fuel_rules', ('survey_field', 'parameter_or_mapping')),
}
RULE_FIELDS = (
    'rule_id', 'data_issue', 'resolution_method', 'warning_code',
    'exclude_from_model_default', 'exclusion_scope',
    'exclude_from_category_statistics', 'item_category', 'citation', 'notes',
)
FLAG_FIELDS = ('exclude_from_model_default', 'exclude_from_category_statistics')


def read_dwelling_rules(workbook: WorkbookInput) -> dict[str, list[dict]]:
    """Read controlled workbook headers; review_status is not operational data."""
    sid = workbook.source_id
    data = {'literature_sources': [], 'warning_definitions': [],
            'geometry_parameters': [], 'energy_source_mapping': [],
            'dwelling_resolution_rules': []}

    fields = ('citation_key', 'author', 'year', 'title', 'URL')
    for r, raw in workbook.rows('literature_sources', fields):
        where = f'literature_sources row {r}'
        row = {k: text_value(raw[k], where, required=k in ('citation_key', 'author', 'title'))
               for k in fields if k != 'year'}
        row.update(year=number(raw['year'], where, integer=True, minimum=0), source_id=sid)
        data['literature_sources'].append(row)

    fields = ('warning_code', 'warning_category', 'warning_severity', 'warning_description')
    for r, raw in workbook.rows('warning_definitions', fields):
        row = {k: text_value(raw[k], f'warning_definitions row {r}: {k}', required=True)
               for k in fields}
        data['warning_definitions'].append(row)

    fields = ('parameter_name', 'value', 'unit', 'citation', 'notes')
    for r, raw in workbook.rows('geometry_parameters', fields, ('review_status',)):
        where = f'geometry_parameters row {r}'
        row = {k: text_value(raw[k], where, required=k == 'parameter_name')
               for k in fields if k != 'value'}
        row.update(value=number(raw['value'], where, required=True), source_id=sid, source_row=r)
        data['geometry_parameters'].append(row)

    fields = ('energy_source', 'item_name', 'mapping_status', 'warning_code', 'notes', 'citation')
    for r, raw in workbook.rows('energy_sources', fields, ('review_status',)):
        row = {k: text_value(raw[k], f'energy_sources row {r}: {k}',
                             required=k in ('energy_source', 'mapping_status')) for k in fields}
        row.update(source_id=sid, source_row=r)
        data['energy_source_mapping'].append(row)

    for sheet, (category, table, detail_fields) in RULE_SHEETS.items():
        data[table] = []
        for r, raw in workbook.rows(sheet, RULE_FIELDS + detail_fields, ('review_status',)):
            where = f'{sheet} row {r}'
            row = {k: text_value(raw[k], f'{where}: {k}',
                                 required=k in ('rule_id', 'resolution_method', 'item_category'))
                   for k in RULE_FIELDS if k not in FLAG_FIELDS}
            row.update({k: number(raw[k], f'{where}: {k}', required=True,
                                  integer=True, minimum=0, maximum=1) for k in FLAG_FIELDS})
            row.update(rule_category=category, source_id=sid, source_row=r)
            data['dwelling_resolution_rules'].append(row)
            detail = {k: text_value(raw[k], f'{where}: {k}', required=k == 'survey_field')
                      for k in detail_fields}
            data[table].append({'rule_id': row['rule_id'], **detail})

    # Reject duplicate keys before upserts. Foreign keys and CHECK constraints
    # enforce the remaining relationships when the rows are written.
    for table, key in (('literature_sources', 'citation_key'),
                       ('warning_definitions', 'warning_code'),
                       ('geometry_parameters', 'parameter_name'),
                       ('energy_source_mapping', 'energy_source'),
                       ('dwelling_resolution_rules', 'rule_id')):
        keys = [row[key] for row in data[table]]
        if len(keys) != len(set(keys)):
            raise ValueError(f'{table}: duplicate {key}')
    return data


def validate_dwelling_rules(con: sqlite3.Connection, data: dict[str, list[dict]]) -> None:
    """Check the few relationships not covered by the schema itself."""
    citations = key_set(con, 'literature_sources', 'citation_key') | {
        row['citation_key'] for row in data['literature_sources']}
    for table in ('geometry_parameters', 'energy_source_mapping', 'dwelling_resolution_rules'):
        for row in data[table]:
            missing = {key.strip() for key in (row['citation'] or '').split(',') if key.strip()} - citations
            if missing:
                raise ValueError(f'{table}: unknown citation keys {sorted(missing)}')

    item_types = dict(con.execute('SELECT item_name, type FROM item_dictionary'))
    for row in data['energy_source_mapping']:
        if row['item_name'] is not None and item_types.get(row['item_name']) != 'item_fuel':
            raise ValueError(f'{row["energy_source"]}: expected a defined fuel item')
    categories = {row['rule_id']: row['item_category'] for row in data['dwelling_resolution_rules']}
    for row in data['dwelling_inventory_rules']:
        if row['proxy_item_name'] is not None and item_types.get(row['proxy_item_name']) != categories[row['rule_id']]:
            raise ValueError(f'{row["rule_id"]}: proxy item must match the rule inventory category')


def invalidate_dwelling_results(con: sqlite3.Connection) -> int:
    """Clear resolved and statistical outputs; retain survey and warning history."""
    # Statistical tables are not linked to individual dwellings. Clear them
    # explicitly, including pooled rows, before replacing any resolved inputs.
    count = invalidate_statistical_results(con)
    count += sum(con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                 for table in ('dwelling_resolved', 'dwelling_inventory_resolved', 'dwelling_rule_assignments'))
    # Child inventory and assignment rows cascade from dwelling_resolved.
    con.execute('DELETE FROM dwelling_resolved')
    return count


def ingest_dwelling_resolution(con: sqlite3.Connection, workbook: WorkbookInput, path: Path) -> dict:
    """Replace the dwelling rules snapshot within the caller's transaction."""
    started = utc_now_iso()
    if active_source(con, 'vocab') is None:
        raise ValueError('Ingest the item and material vocabulary before dwelling rules.')
    data = read_dwelling_rules(workbook)
    validate_dwelling_rules(con, data)

    invalidated = invalidate_dwelling_results(con)
    # The three detail tables cascade from the parent. Warning and literature
    # definitions are shared catalogues, not part of this replacement snapshot.
    replaced_tables = ('dwelling_resolution_rules', 'dwelling_geometry_rules',
                       'dwelling_inventory_rules', 'dwelling_fuel_rules',
                       'geometry_parameters', 'energy_source_mapping')
    deleted = sum(con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                  for table in replaced_tables)
    for table in ('dwelling_resolution_rules', 'geometry_parameters', 'energy_source_mapping'):
        con.execute(f'DELETE FROM {table}')

    activate_source(con, workbook.source_id, SOURCE_TYPE, path, 'IS dwelling resolution rules')
    inserted = updated = 0
    for table, key in (('literature_sources', 'citation_key'), ('warning_definitions', 'warning_code')):
        existing = key_set(con, table, key)
        incoming = {row[key] for row in data[table]}
        inserted += len(incoming - existing)
        updated += len(incoming & existing)
        insert_rows(con, table, data[table], key=key)
    for table in replaced_tables:
        insert_rows(con, table, data[table])
        inserted += len(data[table])

    record_ingest_run(con, IngestLogEntry(
        source_id=workbook.source_id, data_source_type=SOURCE_TYPE,
        action='ingest', status='success',
        message=f'Replaced dwelling rules; {updated} shared definitions refreshed; '
                f'{invalidated} derived dwelling/statistical rows invalidated.',
        started_utc=started, finished_utc=utc_now_iso(),
        rows_inserted=inserted, rows_deleted=deleted + invalidated,
    ))
    return {**{table: len(rows) for table, rows in data.items()},
            'definitions_updated': updated, 'rows_deleted': deleted,
            'derived_rows_invalidated': invalidated}
