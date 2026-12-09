"""Shared ingestion utilities, based on the original SF module.

General database, hashing and logging helpers are retained from SF.
Canonical-workbook helpers support the IS ingestion modules and can be reused
in SF where appropriate. Database-specific deletion/invalidation belongs in
source-specific modules, rather than these shared utilities.
"""
from __future__ import annotations

import hashlib   # SHA-256 source IDs
import io
import math
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from openpyxl import load_workbook

# --------------------------------------------------
# Create UTC time 
def utc_now_iso() -> str:
    """Returns current date/time as ISO-8601 string in UTC."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

# --------------------------------------------------
# DB connection helper
def db_connect(db_path: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open an existing SQLite database with foreign keys enabled.

    Read-only mode is available for previews. Normal mode does not implicitly
    create a missing database. As in SF, callers choose their own row_factory.
    """
    mode = "ro" if read_only else "rw"
    con = sqlite3.connect(Path(db_path).resolve().as_uri() + f"?mode={mode}", uri=True)
    con.execute("PRAGMA foreign_keys = ON;")
    return con

# --------------------------------------------------
# Create a unique hash (source_id) for primary key
def compute_source_id(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """
    Compute SHA-256 hash (64 char hex string) of file contents.
    (Chunks first to avoid loading the entire file into memory.)

    This is used as a stable, content-addressed source_id:
    Stored as sources.source_id
    Note: identical file contents -> identical source_id
    (so any file change -> new source_id)
    """
    file_path = Path(file_path)
    h = hashlib.sha256()
    with file_path.open("rb") as f:  # rb = binary read mode
        while True:
            chunk = f.read(chunk_size)   # reads up to 1MB
            if not chunk:
                break
            h.update(chunk)   # feeds the chunk into the hash
    return h.hexdigest()

# --------------------------------------------------
# Fetch existing source_ids for a data_source_type
def fetch_existing_source_ids(
    con: sqlite3.Connection, 
    data_source_type: str,
) -> set[str]:
    """
    Return all existing source_id values in sources for the given data_source_type.
    """
    rows = con.execute(
        "select source_id from sources where data_source_type = ?",
        (data_source_type,),  # data_source_type is a 1-tuple so trailing comma matters
    ).fetchall() # returns a list
    return {r[0] for r in rows}  # builds a set containing the first column (source_id) of each row

# --------------------------------------------------
# Table inspection for robust logging
# (ingest_log may change so detects what actually exists, rather than what it expects)
# Note: internal function (hence leading underscore)
def _table_columns(con: sqlite3.Connection, table_name: str) -> set[str]:
    """Returns a set of column names for ingest_log (or empty set if table is missing)."""
    rows = con.execute(f"PRAGMA table_info({table_name})").fetchall()
    # PRAGMA table_info returns: cid, name, type, notnull, dflt_value, PK
    return {r[1] for r in rows} if rows else set()   # r[1] is column name

# Row insertion
# Note: internal function (hence leading underscore)
def _insert_row(con: sqlite3.Connection, table: str, values: dict[str, Any]) -> None:
    """
    Insert a row using only keys present in the table.
        - keys (k) must be actual columns
        - values (v) must not be None (avoid inserting nulls)
    Ignores extra keys (helps keep code resilient as schema evolves).
    Calls _table_columns() for detection of column names.
    """
    cols = _table_columns(con, table)
    if not cols:
        raise RuntimeError(f"Table '{table}' not found in database.")

    filtered = {k: v for k, v in values.items() if k in cols and v is not None}
    if not filtered:
        # Nothing to insert (e.g. table exists but our provided fields don't match)
        raise RuntimeError(
            f"Table '{table}' exists but none of the provided fields match its columns.\n"
            f"Provided keys: {sorted(values.keys())}\n"
            f"Table columns: {sorted(cols)}"
        )

    # Builds the insert statement dynamically
    keys = list(filtered.keys()) # list of columns to insert
    placeholders = ", ".join(["?"] * len(keys)) # creates a string with right number of placeholders
    sql = f"INSERT INTO {table} ({', '.join(keys)}) VALUES ({placeholders})"
    
    # Executes with the values in matching order
    # (converts to a tuple becayse SQLite's API expects a sequence)
    con.execute(sql, tuple(filtered[k] for k in keys))

# --------------------------------------------------
# Record the ingest run in ingest_log
@dataclass(frozen=True)
class IngestLogEntry:   # Defines a dataclass to store log fields
    """
    A flexible log entry.
    Only fields that exist in your ingest_log table will be inserted.
    (Each is optional; if missing defaults to None.)

    Dataclass can be extended later without breaking older DBs.
    """
    source_id: str | None = None
    data_source_type: str | None = None
    action: str | None = None          # e.g. "ingest", "prune", "delete"
    status: str | None = None          # e.g. "success", "failed", "dry_run"
    message: str | None = None
    file_path: str | None = None
    file_name: str | None = None
    started_utc: str | None = None
    finished_utc: str | None = None
    rows_inserted: int | None = None
    rows_deleted: int | None = None

# Builds a dictionary of candidate -> value pairs
def record_ingest_run(con: sqlite3.Connection, entry: IngestLogEntry) -> None:
    """
    Insert a row into ingest_log.

    Should be schema-tolerant:
    it will insert only the fields that exist in the current ingest_log table.

    Calls _insert_row() to identify/insert real columns and keys
    """
    values = {
        "source_id": entry.source_id,
        "data_source_type": entry.data_source_type,
        "action": entry.action,
        "status": entry.status,
        "message": entry.message,
        "file_path": entry.file_path,
        "file_name": entry.file_name,
        "started_utc": entry.started_utc,
        "finished_utc": entry.finished_utc,
        "rows_inserted": entry.rows_inserted,
        "rows_deleted": entry.rows_deleted,
        # Possible columns that might used in future schema (add/delete as necessary):
        "date_started_utc": entry.started_utc,
        "date_finished_utc": entry.finished_utc,
        "notes": entry.message,
    }
    _insert_row(con, "ingest_log", values)



# --------------------------------------------------
# Canonical workbook ingestion helpers
def insert_rows(con: sqlite3.Connection, table: str, rows: list[dict], *, key: str | None = None) -> None:
    """Insert or upsert explicit, internally defined column names."""
    if not rows:
        return
    columns = list(rows[0])
    sql = f'INSERT INTO {table} ({", ".join(columns)}) VALUES ({", ".join("?" for _ in columns)})'
    if key:
        sql += f' ON CONFLICT({key}) DO UPDATE SET ' + ', '.join(f'{c}=excluded.{c}' for c in columns if c != key)
    con.executemany(sql, [tuple(row[c] for c in columns) for row in rows])


def scan_canonical(raw_dir: str | Path, filename: str) -> list[Path]:
    path = Path(raw_dir) / filename
    if not path.is_file():
        raise FileNotFoundError(f'Expected canonical workbook: {path}')
    return [path]


def validate_single_file(files: list[str | Path], filename: str) -> Path:
    if len(files) != 1:
        raise ValueError(f'Expected exactly one workbook: {filename}')
    path = Path(files[0])
    if path.name.casefold() != filename.casefold() or not path.is_file():
        raise ValueError(f'Expected existing workbook named {filename}; got {path}')
    return path


def blank(value: Any) -> bool:
    return value is None or isinstance(value, str) and not value.strip()


def text_value(value: Any, where: str, *, required: bool = False) -> str | None:
    if blank(value):
        if required:
            raise ValueError(f'{where}: required text is missing')
        return None
    if not isinstance(value, str):
        raise ValueError(f'{where}: expected text, got {value!r}')
    return value


def number(value: Any, where: str, *, required: bool = False, integer: bool = False,
           minimum: float | None = None, maximum: float | None = None) -> float | int | None:
    if blank(value):
        if required:
            raise ValueError(f'{where}: required number is missing')
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'{where}: expected a finite Excel number, got {value!r}')
    if integer and int(value) != value:
        raise ValueError(f'{where}: expected an integer, got {value!r}')
    if minimum is not None and value < minimum or maximum is not None and value > maximum:
        raise ValueError(f'{where}: value outside allowed range: {value!r}')
    return int(value) if integer else float(value)


class WorkbookInput:
    """Read cached Excel values and identify uncached formulas in input sheets.

    One byte snapshot is used for both hashing and reading the workbook.
    openpyxl does not calculate formulas; recalculate/save in Excel first.
    """
    def __init__(self, path: Path):
        data = path.read_bytes()
        self.source_id = hashlib.sha256(data).hexdigest()
        self.values = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        self.formulas = load_workbook(io.BytesIO(data), data_only=False, read_only=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.values.close()
        self.formulas.close()

    def rows(self, sheet: str, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> list[tuple[int, dict]]:
        if sheet not in self.values.sheetnames:
            raise ValueError(f'Missing worksheet: {sheet}')
        values = self.values[sheet].iter_rows()
        formulas = self.formulas[sheet].iter_rows()
        headers = [c.value for c in next(values)]
        next(formulas)
        present = [h for h in headers if not blank(h)]
        if len(set(present)) != len(present):
            raise ValueError(f'{sheet}: duplicate column headers')
        missing = set(required) - set(present)
        extra = set(present) - set(required) - set(optional)
        if missing or extra:
            raise ValueError(f'{sheet}: missing columns {sorted(missing)}; unexpected columns {sorted(extra)}')
        result = []
        for rownum, (row, raw_row) in enumerate(zip(values, formulas), start=2):
            record = {}
            for header, cell, raw in zip(headers, row, raw_row):
                if blank(header):
                    if not blank(cell.value) or raw.data_type == 'f':
                        raise ValueError(f'{sheet} row {rownum}: value under blank header')
                    continue
                if cell.data_type == 'e' or raw.data_type == 'f' and cell.value is None:
                    raise ValueError(f'{sheet} row {rownum}, {header}: Excel error or uncached formula; recalculate and save')
                record[header] = None if blank(cell.value) else cell.value
            if any(value is not None for value in record.values()):
                result.append((rownum, {**dict.fromkeys(required + optional), **record}))
        return result


def active_source(con: sqlite3.Connection, source_type: str) -> str | None:
    row = con.execute('SELECT source_id FROM sources WHERE data_source_type=? AND is_active=1', (source_type,)).fetchone()
    return row[0] if row else None


def activate_source(con: sqlite3.Connection, source_id: str, source_type: str, path: Path, description: str) -> None:
    old = con.execute('SELECT data_source_type FROM sources WHERE source_id=?', (source_id,)).fetchone()
    if old and old[0] != source_type:
        raise ValueError('Identical source hash already registered under another input type')
    con.execute('UPDATE sources SET is_active=0 WHERE data_source_type=? AND is_active=1', (source_type,))
    con.execute('''INSERT INTO sources (source_id,data_source_type,source_description,source_org,file_name,file_path,date_imported_utc,is_active)
                   VALUES (?,?,?,?,?,?,?,1) ON CONFLICT(source_id) DO UPDATE SET is_active=1''',
                (source_id, source_type, description, 'internal', path.name, str(path.resolve()), utc_now_iso()))


def key_set(con: sqlite3.Connection, table: str, column: str) -> set[str]:
    return {row[0] for row in con.execute(f'SELECT {column} FROM {table}')}


def run_canonical_ingest(db_path: Path, path: Path, source_type: str,
                         write: Callable, *, apply: bool, expected_schema_version: int | None = None) -> dict:
    """Use the identical transaction for preview and apply.

    Preview copies the current small inventory DB into memory; it never writes
    to the actual DB. Apply is called only while the dispatcher holds the lock.
    """
    with closing(db_connect(db_path, read_only=not apply)) as db:
        db.row_factory = sqlite3.Row
        if expected_schema_version is not None and db.execute('PRAGMA user_version').fetchone()[0] != expected_schema_version:
            raise ValueError(f'Expected schema v{expected_schema_version}. Run the database initialiser first.')
        with WorkbookInput(path) as workbook:
            if active_source(db, source_type) == workbook.source_id:
                return {'file': str(path), 'source_id': workbook.source_id, 'unchanged': True}
            if apply:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    result = write(db, workbook, path)
                    if db.execute('PRAGMA foreign_key_check').fetchone() is not None:
                        raise ValueError('Foreign key check failed; changes rolled back')
            else:
                with closing(sqlite3.connect(':memory:')) as preview:
                    db.backup(preview)
                    preview.row_factory = sqlite3.Row
                    preview.execute('PRAGMA foreign_keys=ON')
                    with preview:
                        result = write(preview, workbook, path)
                        if preview.execute('PRAGMA foreign_key_check').fetchone() is not None:
                            raise ValueError('Foreign key check failed in preview')
            return {'file': str(path), 'source_id': workbook.source_id, 'unchanged': False, **result}
