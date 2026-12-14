"""Register code-defined emissions references in the shared literature catalogue.

The editable Python parameter file is the provenance source for these records,
using the existing content-hash source convention. Only ``sources``,
``literature_sources`` and ``ingest_log`` can be written here. Inventory inputs,
PMFs and derived results are never invalidated or rebuilt.

The model runner owns its database lock and SQL transaction. Preview does not
require catalogue registration. Reporting calls the read-only validation
function; it never registers or changes references.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Any

from scripts.fire import emission_parameters
from scripts.ingest_utils import (
    IngestLogEntry, compute_source_id, record_ingest_run, utc_now_iso,
)


SOURCE_TYPE = "emission_parameters"
BIBLIOGRAPHIC_FIELDS = ("citation_key", "author", "year", "title", "URL")
BUILD_HINT = (
    "Run python -m scripts.model --profile <profile> --db <db> "
    "--type fire_emissions --apply, then rerun the report."
)


def _record(conn: sqlite3.Connection, sql: str, values: tuple = ()) -> dict | None:
    """Read a dictionary without changing the caller's row factory."""
    try:
        cursor = conn.execute(sql, values)
        row = cursor.fetchone()
    except sqlite3.OperationalError as exc:
        raise ValueError(
            "Cannot read the emissions literature catalogue. The existing "
            "schema-v8 sources and literature_sources tables are required. "
            f"{exc}"
        ) from exc
    return (dict(zip((column[0] for column in cursor.description), row))
            if row is not None else None)


def _definitions() -> tuple[dict[str, Any], ...]:
    """Validate the small built-in catalogue before any database changes."""
    definitions = []
    keys = set()
    for supplied in emission_parameters.EMISSION_LITERATURE:
        if not isinstance(supplied, dict) or set(BIBLIOGRAPHIC_FIELDS) - set(supplied):
            raise ValueError(
                "Each EMISSION_LITERATURE entry must define citation_key, "
                "author, year, title and URL."
            )
        record = {field: supplied[field] for field in BIBLIOGRAPHIC_FIELDS}
        for field in ("citation_key", "author", "title", "URL"):
            if not isinstance(record[field], str) or not record[field].strip():
                raise ValueError(
                    f"Emissions citation {record['citation_key']!r} has an invalid {field}."
                )
        if record["year"] is not None and (
            isinstance(record["year"], bool) or not isinstance(record["year"], int)
            or record["year"] <= 0
        ):
            raise ValueError(f"Emissions citation {record['citation_key']!r} has an invalid year.")
        if record["citation_key"] in keys:
            raise ValueError(f"Duplicate emissions citation_key {record['citation_key']!r}.")
        keys.add(record["citation_key"])
        definitions.append(record)
    if not definitions:
        raise ValueError("EMISSION_LITERATURE must contain at least one reference.")
    return tuple(definitions)


def _existing(conn: sqlite3.Connection, citation_key: str) -> dict | None:
    return _record(
        conn,
        "SELECT l.citation_key, l.author, l.year, l.title, l.URL, l.source_id, "
        "s.data_source_type AS provenance_type "
        "FROM literature_sources AS l LEFT JOIN sources AS s ON s.source_id=l.source_id "
        "WHERE l.citation_key=?",
        (citation_key,),
    )


def _same_definition(existing: dict, expected: dict) -> bool:
    return all(existing[field] == expected[field] for field in BIBLIOGRAPHIC_FIELDS)


def sync_emission_literature(conn: sqlite3.Connection) -> dict:
    """Merge emissions references inside the caller's locked transaction.

    Matching references supplied by another input retain their provenance.
    Conflicting externally supplied definitions fail before any write. Definitions
    previously supplied by this parameter module may be refreshed. An identical
    repeat performs no writes, including no timestamp or log update.
    """
    if not conn.in_transaction:
        raise ValueError("Emissions reference registration requires the model runner's SQL transaction.")
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise ValueError("Emissions reference registration requires foreign_keys=ON on the caller's connection.")

    definitions = _definitions()
    parameter_file = Path(emission_parameters.__file__).resolve()
    source_id = compute_source_id(parameter_file)
    current_source = _record(conn, "SELECT * FROM sources WHERE source_id=?", (source_id,))
    if current_source is not None and current_source["data_source_type"] != SOURCE_TYPE:
        raise ValueError(
            "The emissions parameter-file hash is already registered under "
            f"source type {current_source['data_source_type']!r}. Reconcile the "
            "sources provenance record before applying emissions; no existing source was overwritten."
        )

    # Plan every reference before touching any source/catalogue row. This also
    # protects against callers accidentally committing after a conflict error.
    inserts, updates = [], []
    for expected in definitions:
        citation_key = expected["citation_key"]
        existing = _existing(conn, citation_key)
        if existing is None:
            inserts.append(expected)
            continue
        if existing["provenance_type"] is None:
            raise ValueError(
                f"Emissions citation {citation_key!r} has no valid sources provenance record. "
                "Repair its source_id before applying emissions."
            )
        matches = _same_definition(existing, expected)
        owned = existing["provenance_type"] == SOURCE_TYPE
        if not matches and not owned:
            raise ValueError(
                f"Emissions citation {citation_key!r} conflicts with an existing "
                f"{existing['provenance_type']!r} reference. Reconcile that "
                "literature_sources definition with EMISSION_LITERATURE, or use a "
                "distinct citation_key for a different publication. No existing reference was overwritten."
            )
        if owned and (not matches or existing["source_id"] != source_id):
            updates.append(expected)

    started = utc_now_iso()
    old_active_sources = conn.execute(
        "SELECT source_id FROM sources WHERE data_source_type=? AND is_active=1 AND source_id<>?",
        (SOURCE_TYPE, source_id),
    ).fetchall()
    source_rows_changed = 0
    if old_active_sources:
        source_rows_changed = conn.execute(
            "UPDATE sources SET is_active=0 WHERE data_source_type=? AND is_active=1 AND source_id<>?",
            (SOURCE_TYPE, source_id),
        ).rowcount
    if current_source is None:
        conn.execute(
            "INSERT INTO sources (source_id, data_source_type, source_description, "
            "source_org, file_name, file_path, date_imported_utc, notes, is_active) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)",
            (source_id, SOURCE_TYPE, "IS emissions parameters and literature references",
             "internal", parameter_file.name, str(parameter_file), started,
             "Code-defined emissions inputs. source_id is the SHA-256 of the actual "
             "parameter Python file; no separate input workbook is used."),
        )
        source_rows_changed += 1
    elif current_source["is_active"] != 1:
        conn.execute("UPDATE sources SET is_active=1 WHERE source_id=?", (source_id,))
        source_rows_changed += 1

    for expected in inserts:
        conn.execute(
            "INSERT INTO literature_sources (citation_key, author, year, title, URL, source_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (*[expected[field] for field in BIBLIOGRAPHIC_FIELDS], source_id),
        )
    for expected in updates:
        conn.execute(
            "UPDATE literature_sources SET author=?, year=?, title=?, URL=?, source_id=? "
            "WHERE citation_key=?",
            (expected["author"], expected["year"], expected["title"], expected["URL"],
             source_id, expected["citation_key"]),
        )

    changed = bool(source_rows_changed or inserts or updates)
    if changed:
        record_ingest_run(conn, IngestLogEntry(
            source_id=source_id, data_source_type=SOURCE_TYPE,
            action="register_literature", status="success",
            message=(f"Emissions references: {len(inserts)} inserted, {len(updates)} updated; "
                     f"{source_rows_changed} provenance rows changed. Inventory inputs, PMFs "
                     "and derived model-result tables were not modified."),
            started_utc=started, finished_utc=utc_now_iso(),
            rows_inserted=len(inserts), rows_deleted=0,
        ))
    return {
        "database_changed": changed,
        "literature_rows_inserted": len(inserts),
        "literature_rows_updated": len(updates),
        "source_rows_changed": source_rows_changed,
        "ingest_log_rows_inserted": int(changed),
        "source_id": source_id,
        "citation_keys": [record["citation_key"] for record in definitions],
    }


def validate_emission_literature(conn: sqlite3.Connection) -> dict:
    """Check the references used by the current parameters without writing."""
    definitions = _definitions()
    for expected in definitions:
        citation_key = expected["citation_key"]
        existing = _existing(conn, citation_key)
        if existing is None:
            raise ValueError(
                f"Emissions citation {citation_key!r} is missing from literature_sources. {BUILD_HINT}"
            )
        if existing["provenance_type"] is None:
            raise ValueError(
                f"Emissions citation {citation_key!r} has no valid sources provenance record. "
                "Repair its source_id before rerunning the report."
            )
        if not _same_definition(existing, expected):
            raise ValueError(
                f"Emissions citation {citation_key!r} differs from the parameter module's "
                f"bibliographic definition. {BUILD_HINT} An externally supplied conflicting "
                "reference must be reconciled or assigned a distinct citation_key."
            )
    return {
        "citation_keys": [record["citation_key"] for record in definitions],
        "literature_rows_validated": len(definitions),
    }
