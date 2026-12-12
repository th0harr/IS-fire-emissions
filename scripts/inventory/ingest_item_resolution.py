"""Dispatcher-facing rules wrapper for both canonical IS resolution workbooks.

Keep the SF five-function interface and use the existing canonical ingestion
helper for each workbook. The CLI type remains 'rules'. Each input has its own
source type, content hash and replacement transaction.
"""
from pathlib import Path
from scripts.inventory.init_IS_inventory_db import SCHEMA_VERSION
from scripts.ingest_utils import scan_canonical, validate_single_file, run_canonical_ingest
from scripts.inventory import item_resolution, dwelling_resolution

RULE_INGESTERS = {
    item_resolution.EXPECTED_FILENAME: (item_resolution.SOURCE_TYPE, item_resolution.ingest_item_resolution),
    dwelling_resolution.EXPECTED_FILENAME: (dwelling_resolution.SOURCE_TYPE, dwelling_resolution.ingest_dwelling_resolution),
}


def scan_inputs(raw_dir):
    return [path for filename in RULE_INGESTERS for path in scan_canonical(raw_dir, filename)]


def _run_file(db_path, file, *, apply):
    path = Path(file)
    entry = RULE_INGESTERS.get(path.name)
    if entry is None:
        raise ValueError(f'Expected a canonical rules workbook: {", ".join(RULE_INGESTERS)}')
    source_type, write = entry
    path = validate_single_file([path], path.name)
    return run_canonical_ingest(Path(db_path), path, source_type, write,
                                apply=apply, expected_schema_version=SCHEMA_VERSION)


def plan(db_path, raw_dir, input_files):
    details, new_files = [], []
    for file in input_files:
        result = _run_file(db_path, file, apply=False)
        details.append(result)
        if not result['unchanged']:
            new_files.append(Path(file))
    return {'new': new_files, 'already_ingested': len(details) - len(new_files), 'details': details}


def prune_preview(db_path, raw_dir):
    # Canonical workbooks are replaced/updated, not pruned separately.
    return []


def prune_apply(db_path, raw_dir):
    return {'rows_deleted': 0, 'note': 'not applicable to canonical workbooks'}


def ingest_apply(db_path, raw_dir, new_files):
    if not new_files:
        return {'unchanged': True}
    return [_run_file(db_path, file, apply=True) for file in new_files]
