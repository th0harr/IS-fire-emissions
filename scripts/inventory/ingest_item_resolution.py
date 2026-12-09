"""Dispatcher-facing wrapper for IS_inventory_resolution.xlsx."""
from pathlib import Path
from scripts.inventory.init_IS_inventory_db import SCHEMA_VERSION
from scripts.ingest_utils import scan_canonical, validate_single_file, run_canonical_ingest
from scripts.inventory.item_resolution import ingest_item_resolution, EXPECTED_FILENAME, SOURCE_TYPE


def scan_inputs(raw_dir):
    return scan_canonical(raw_dir, EXPECTED_FILENAME)


def plan(db_path, raw_dir, input_files):
    path = validate_single_file(input_files, EXPECTED_FILENAME)
    details = run_canonical_ingest(Path(db_path), path, SOURCE_TYPE, ingest_item_resolution, apply=False, expected_schema_version=SCHEMA_VERSION)
    return {'new': [] if details['unchanged'] else [path], 'already_ingested': int(details['unchanged']), 'details': details}


def prune_preview(db_path, raw_dir):
    # Canonical workbooks are replaced/updated, not pruned separately.
    return []


def prune_apply(db_path, raw_dir):
    return {'rows_deleted': 0, 'note': 'not applicable to canonical workbooks'}


def ingest_apply(db_path, raw_dir, new_files):
    if not new_files:
        return {'unchanged': True}
    path = validate_single_file(new_files, EXPECTED_FILENAME)
    return run_canonical_ingest(Path(db_path), path, SOURCE_TYPE, ingest_item_resolution, apply=True, expected_schema_version=SCHEMA_VERSION)
