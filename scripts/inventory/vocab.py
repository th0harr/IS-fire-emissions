"""Read and stage IS item/material definitions, without resolving parameters.

Workbook headers are matched by name. Material source is now composition_source;
legacy v5 files with 'source' are also accepted, without changing their contents.
"""
from __future__ import annotations

import math
from pathlib import Path
import sqlite3

from scripts.ingest_utils import (
    WorkbookInput, IngestLogEntry, activate_source, insert_rows,
    key_set, number, record_ingest_run, text_value, utc_now_iso,
)
from scripts.inventory.item_resolution import validate_rules, invalidate_item_results

EXPECTED_FILENAME = 'IS_item_material_inputs.xlsx'
SOURCE_TYPE = 'vocab'


def unique(rows: list[dict], key: str, sheet: str) -> None:
    keys = [row[key] for row in rows]
    if len(set(keys)) != len(keys):
        raise ValueError(f'{sheet}: duplicate {key}')


def read_vocab(workbook: WorkbookInput) -> dict[str, list[dict]]:
    sid = workbook.source_id
    literature, materials, items, components, geometry = [], [], [], [], []

    # Bibliographic references (not the same as the sources provenance table).
    for r, raw in workbook.rows('sources', ('citation_key', 'author', 'year', 'title', 'URL')):
        where = f'sources row {r}'
        literature.append({
            'citation_key': text_value(raw['citation_key'], where, required=True),
            'author': text_value(raw['author'], where, required=True),
            'year': number(raw['year'], where, integer=True, minimum=0),
            'title': text_value(raw['title'], where, required=True),
            'URL': text_value(raw['URL'], where), 'source_id': sid})
    unique(literature, 'citation_key', 'sources')

    # Independently specified material properties. NULL is distinct from zero.
    fraction_cols = ('kgC_kg', 'ratio_fossil', 'ratio_biog', 'carbon_dry_kgC_kg', 'dry_matter_fraction')
    material_required = ('material_name', 'material_description', 'density_kg_m3', *fraction_cols, 'calorific_value_MJ_kg')
    material_optional = ('density_basis', 'calorific_value_basis', 'calorific_value_source', 'notes', 'composition_source', 'source')
    material_source_header = {c.value for c in next(workbook.values['materials'].iter_rows())}
    if not {'composition_source', 'source'} & material_source_header:
        raise ValueError('materials: expected composition_source (or legacy source) column')
    for r, raw in workbook.rows('materials', material_required, material_optional):
        where = f'materials row {r}'
        row = {k: text_value(raw[k], f'{where}: {k}', required=True) for k in material_required[:2]}
        row['density_kg_m3'] = number(raw['density_kg_m3'], f'{where}: density_kg_m3', minimum=0)
        if row['density_kg_m3'] == 0:
            raise ValueError(f'{where}: density must be positive or blank')
        row.update({k: number(raw[k], f'{where}: {k}', minimum=0, maximum=1) for k in fraction_cols})
        row['calorific_value_MJ_kg'] = number(raw['calorific_value_MJ_kg'], f'{where}: calorific_value_MJ_kg', minimum=0)
        row.update({k: text_value(raw[k], f'{where}: {k}') for k in material_optional if k != 'source'})
        legacy = text_value(raw['source'], f'{where}: source')
        if row['composition_source'] is not None and legacy is not None and row['composition_source'] != legacy:
            raise ValueError(f'{where}: conflicting source and composition_source fields')
        if row['composition_source'] is None:
            row['composition_source'] = legacy
        if row['ratio_fossil'] is not None and row['ratio_biog'] is not None:
            if not math.isclose(row['ratio_fossil'] + row['ratio_biog'], 1, rel_tol=0, abs_tol=1e-6):
                # Non-combustibles may explicitly specify both origins as zero.
                if not (row['kgC_kg'] == 0 and row['ratio_fossil'] == row['ratio_biog'] == 0):
                    raise ValueError(f'{where}: fossil and biogenic ratios must sum to one')
        row['source_id'] = sid
        materials.append(row)
    unique(materials, 'material_name', 'materials')
    material_names = {row['material_name'] for row in materials}

    # Item metadata and normalised component rows. Preserve original fractions.
    item_required = ('item_name', 'item_description', 'type', 'item_mass_kg', 'reference_unit')
    item_optional = ('source', 'notes', 'status')
    component_headers = tuple(f'component{i}_{k}' for i in range(1,5) for k in ('name', 'material', 'mass_contribution'))
    for r, raw in workbook.rows('items', item_required + component_headers, item_optional):
        where = f'items row {r}'
        row = {k: text_value(raw[k], f'{where}: {k}', required=True) for k in item_required if k != 'item_mass_kg'}
        row['item_mass_kg'] = number(raw['item_mass_kg'], f'{where}: item_mass_kg', minimum=0)
        row.update({k: text_value(raw[k], f'{where}: {k}') for k in item_optional})
        row['source_id'] = sid
        items.append(row)
        fractions = []
        for i in range(1,5):
            name, material, fraction = (raw[f'component{i}_{k}'] for k in ('name','material','mass_contribution'))
            if name is material is fraction is None:
                continue
            comp = {'item_name': row['item_name'], 'component_number': i,
                    'component_name': text_value(name, where), 'material_name': text_value(material, where),
                    'mass_contribution': number(fraction, where, minimum=0, maximum=1)}
            if comp['material_name'] is not None and comp['material_name'] not in material_names:
                raise ValueError(f'{where}: unknown component material {comp["material_name"]!r}')
            fractions.append(comp['mass_contribution'])
            components.append(comp)
        known = sum(f for f in fractions if f is not None)
        if known > 1 + 1e-6 or fractions and None not in fractions and not math.isclose(known, 1, rel_tol=0, abs_tol=1e-6):
            raise ValueError(f'{where}: component mass fractions must sum to one (or remain explicitly incomplete)')
    unique(items, 'item_name', 'items')
    item_names = {row['item_name'] for row in items}
    if not item_names or not material_names:
        raise ValueError('Vocabulary must contain item and material definitions')

    # Geometry contains only independent inputs, not densities or derived masses.
    geom_required = ('item_name','material_name','geometry_method','thickness_m','coverage_fraction','stud_width_m','stud_depth_m','reference_unit')
    item_units = {row['item_name']: row['reference_unit'] for row in items}
    for r, raw in workbook.rows('fixed_geometry', geom_required, ('source','notes')):
        where = f'fixed_geometry row {r}'
        row = {k: text_value(raw[k], f'{where}: {k}', required=k=='item_name') for k in ('item_name','material_name','geometry_method','reference_unit','source','notes')}
        row.update({k: number(raw[k], f'{where}: {k}', minimum=0, maximum=1 if k=='coverage_fraction' else None) for k in ('thickness_m','coverage_fraction','stud_width_m','stud_depth_m')})
        if row['item_name'] not in item_names:
            raise ValueError(f'{where}: undefined item {row["item_name"]!r}')
        if row['material_name'] is not None and row['material_name'] not in material_names:
            raise ValueError(f'{where}: undefined material {row["material_name"]!r}')
        if row['reference_unit'] is not None and row['reference_unit'] != item_units[row['item_name']]:
            raise ValueError(f'{where}: reference unit conflicts with item definition')
        geometry.append(row)
    unique(geometry, 'item_name', 'fixed_geometry')
    return {'literature_sources': literature, 'materials': materials, 'item_dictionary': items,
            'item_components': components, 'fixed_geometry': geometry}


def ingest_vocab(con: sqlite3.Connection, workbook: WorkbookInput, path: Path) -> dict:
    """Upsert definitions, replace child rows, and retire obsolete definitions.

    Foreign keys protect existing survey/assumed-inventory references. Rules
    have polymorphic proxy references and therefore need an explicit check.
    The entire operation is committed or rolled back by the caller.
    """
    started = utc_now_iso()
    data = read_vocab(workbook)
    keys = {'literature_sources':'citation_key', 'materials':'material_name', 'item_dictionary':'item_name'}
    new_keys = {table: {row[key] for row in data[table]} for table,key in keys.items()}
    existing_rules = [dict(row) for row in con.execute('SELECT * FROM item_resolution_rules')]
    validate_rules(existing_rules, new_keys['item_dictionary'], new_keys['materials'], key_set(con, 'warning_definitions', 'warning_code'))
    invalidated = invalidate_item_results(con)
    activate_source(con, workbook.source_id, SOURCE_TYPE, path, 'IS item and material vocabulary')
    old_keys = {table: key_set(con, table, key) for table,key in keys.items()}
    inserted = sum(len(new_keys[t] - old_keys[t]) for t in keys)
    updated = sum(len(new_keys[t] & old_keys[t]) for t in keys)
    for table,key in keys.items():
        insert_rows(con, table, data[table], key=key)
    # No derived records remain to reference old component numbers.
    deleted = 0
    for table in ('fixed_geometry', 'item_components'):
        deleted += con.execute(f'DELETE FROM {table}').rowcount
    # Delete obsolete items before obsolete materials. A referenced item cannot
    # be silently removed from the survey or resolution rules.
    # Literature is a shared reference catalogue; do not delete citations absent
    # from this workbook (dwelling rules may still reference them).
    for table in ('item_dictionary','materials'):
        key = keys[table]
        for obsolete in sorted(old_keys[table] - new_keys[table]):
            try:
                deleted += con.execute(f'DELETE FROM {table} WHERE {key}=?', (obsolete,)).rowcount
            except sqlite3.IntegrityError as exc:
                raise ValueError(f'Cannot remove referenced {table} entry {obsolete!r}; update dependent inputs first') from exc
    for table in ('item_components', 'fixed_geometry'):
        insert_rows(con, table, data[table])
        inserted += len(data[table])
    record_ingest_run(con, IngestLogEntry(
        source_id=workbook.source_id, data_source_type=SOURCE_TYPE,
        action='ingest', status='success',
        message=f'{updated} existing definitions refreshed; {invalidated} derived rows invalidated.',
        started_utc=started, finished_utc=utc_now_iso(),
        rows_inserted=inserted, rows_deleted=deleted + invalidated,
    ))
    return {**{table: len(rows) for table,rows in data.items()}, 'definitions_updated': updated,
            'rows_deleted': deleted, 'derived_rows_invalidated': invalidated}
