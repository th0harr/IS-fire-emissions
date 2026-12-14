"""Stage the standardised IS dwelling survey without resolving observations."""
from pathlib import Path
import sqlite3

from scripts.ingest_utils import (
    WorkbookInput, IngestLogEntry, activate_source, insert_rows,
    number, text_value, record_ingest_run, utc_now_iso,
)
from scripts.inventory.dwelling_resolution import invalidate_dwelling_results

EXPECTED_FILENAME = 'dwelling_survey.xlsx'
SOURCE_TYPE = 'survey'
SHEET_NAME = 'dwelling'

# Survey blueprint. All headers are required; only identifiers require values.
IDENTIFIERS = ('case_id', 'settlement_name', 'settlement_code')
AREA_FIELDS = ('area_floor_m2', 'wall_ext_area_m2', 'wall_int_area_m2')
FIXED_ITEM_FIELDS = (
    'wall_ext_cladding_item_name', 'wall_ext_frame_item_name',
    'wall_int_cladding_item_name', 'floor_covering_item_name',
    'roof_covering_item_name', 'roof_frame_item_name',
)
BOOLEAN_FIELDS = ('wall_int_wooden_frame', 'tyres_on_roof')
MOVABLE_TYPES = ('mattress', 'wardrobe', 'cupboard', 'sofa', 'table',
                 'chair', 'sideboard', 'cooker', 'bed_frame')
COUNT_FIELDS = ('tyres_roof_count', *(f'{item}_count' for item in MOVABLE_TYPES),
                'fridge_freezer_count', 'tv_computer_count', 'other_electrical_count')
MOVABLE_ITEM_FIELDS = tuple(f'{item}_item_name' for item in MOVABLE_TYPES)
ENERGY_USES = ('cooking', 'heating', 'lighting', 'other')
ENERGY_FIELDS = tuple(f'{use}_energy_source' for use in ENERGY_USES)
FUEL_QUANTITY_FIELDS = tuple(f'{use}_fuel_quantity' for use in ENERGY_USES)
TEXT_FIELDS = IDENTIFIERS + FIXED_ITEM_FIELDS + BOOLEAN_FIELDS + MOVABLE_ITEM_FIELDS + ENERGY_FIELDS
NUMERIC_FIELDS = AREA_FIELDS + FUEL_QUANTITY_FIELDS
SURVEY_FIELDS = TEXT_FIELDS + COUNT_FIELDS + NUMERIC_FIELDS


def read_dwelling_survey(workbook: WorkbookInput) -> tuple[list[dict], list[dict]]:
    """Read one dwelling per row and extract unique settlement definitions."""
    dwellings = []
    case_ids = set()
    settlements = {}
    settlement_codes = {}

    for rownum, raw in workbook.rows(SHEET_NAME, SURVEY_FIELDS):
        where = f'{SHEET_NAME} row {rownum}'
        row = {field: text_value(raw[field], f'{where}: {field}', required=field in IDENTIFIERS)
               for field in TEXT_FIELDS}
        row.update({field: number(raw[field], f'{where}: {field}', integer=True, minimum=0)
                    for field in COUNT_FIELDS})
        row.update({field: number(raw[field], f'{where}: {field}', minimum=0)
                    for field in NUMERIC_FIELDS})
        for field in BOOLEAN_FIELDS:
            if row[field] not in (None, 'yes', 'no'):
                raise ValueError(f'{where}: {field} must be yes, no or blank')

        # Keep stable external case IDs and consistent settlement name/code pairs.
        case_id = row['case_id']
        if case_id in case_ids:
            raise ValueError(f'{where}: duplicate case_id {case_id!r}')
        case_ids.add(case_id)
        code, name = row['settlement_code'], row['settlement_name']
        if (code in settlements and settlements[code] != name
                or name in settlement_codes and settlement_codes[name] != code):
            raise ValueError(f'{where}: inconsistent settlement name/code pair: {name!r}, {code!r}')
        settlements[code] = name
        settlement_codes[name] = code
        row.update(source_id=workbook.source_id, source_row=rownum)
        dwellings.append(row)

    # Do not accidentally replace the active survey with an empty workbook.
    if not dwellings:
        raise ValueError('Dwelling survey contains no observations')
    return dwellings, [{'settlement_code': code, 'settlement_name': name}
                       for code, name in settlements.items()]


def ingest_dwelling_survey(con: sqlite3.Connection, workbook: WorkbookInput, path: Path) -> dict:
    """Replace the active survey snapshot in the caller's transaction.

    SQLite enforces references to the item dictionary and settlements. No
    missing-data handling, proxy assignment or carbon calculation occurs here.
    Historical source and warning records are preserved; old dwelling links in
    warnings are set to NULL by the schema when observations are replaced.
    """
    started = utc_now_iso()
    dwellings, settlements = read_dwelling_survey(workbook)
    if not con.execute('SELECT 1 FROM item_dictionary LIMIT 1').fetchone():
        raise ValueError('Ingest the item and material vocabulary before the dwelling survey')

    # Clear all resolved and statistical outputs before replacing observations
    # or removing settlements. Pooled statistics cannot be cleared by FKs.
    invalidated = invalidate_dwelling_results(con)
    activate_source(con, workbook.source_id, SOURCE_TYPE, path, 'Standardised IRIS dwelling survey')
    # Delete observations before replacing settlement definitions to respect FKs.
    observations_deleted = con.execute('DELETE FROM dwelling_observations').rowcount
    old_codes = {row[0] for row in con.execute('SELECT settlement_code FROM settlements')}
    new_codes = {row['settlement_code'] for row in settlements}
    insert_rows(con, 'settlements', settlements, key='settlement_code')
    settlements_deleted = 0
    for code in old_codes - new_codes:
        settlements_deleted += con.execute('DELETE FROM settlements WHERE settlement_code=?', (code,)).rowcount
    insert_rows(con, 'dwelling_observations', dwellings)

    rows_deleted = observations_deleted + settlements_deleted
    record_ingest_run(con, IngestLogEntry(
        source_id=workbook.source_id, data_source_type=SOURCE_TYPE,
        action='ingest', status='success',
        message=f'{observations_deleted} previous dwelling observations replaced; '
                f'{len(old_codes & new_codes)} settlement definitions refreshed; '
                f'{invalidated} derived dwelling/statistical rows invalidated.',
        started_utc=started, finished_utc=utc_now_iso(),
        rows_inserted=len(dwellings) + len(new_codes - old_codes),
        rows_deleted=rows_deleted + invalidated,
    ))
    return {'dwelling_observations': len(dwellings), 'settlements': len(settlements),
            'observations_replaced': observations_deleted,
            'settlements_updated': len(old_codes & new_codes), 'rows_deleted': rows_deleted,
            'derived_rows_invalidated': invalidated}
