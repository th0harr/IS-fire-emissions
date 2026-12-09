"""Initialise the IS input database without ingesting any data.

Run from the project root:
    python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from scripts.db_lock import acquire_lock, release_lock
from scripts.path_config import load_local_paths_config, resolve_db_path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 1
EXPECTED_TABLES = {
    "sources", "ingest_log", "literature_sources", "materials",
    "item_dictionary", "item_components", "fixed_geometry", "settlements",
    "dwelling_observations", "geometry_parameters", "assumed_inventory",
    "warning_definitions", "warnings",
}


def init_database(sqlite_path: str | Path) -> None:
    """Create the input schema, never drop or replace an existing database."""
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    db_path = Path(sqlite_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = acquire_lock(db_path, purpose="Initialise IS inventory database")
    try:
        con = sqlite3.connect(db_path)
        try:
            con.execute("PRAGMA foreign_keys = ON;")
            objects = con.execute("""
                SELECT name, type FROM sqlite_master
                WHERE name NOT LIKE 'sqlite_%'
            """).fetchall()
            tables = {name for name, kind in objects if kind == "table"}
            version = con.execute("PRAGMA user_version;").fetchone()[0]

            if objects or version:
                if EXPECTED_TABLES <= tables and version == SCHEMA_VERSION:
                    print(f"IS inventory schema already initialised: {db_path}")
                    print("No changes made.")
                    return
                raise RuntimeError(
                    f"Existing database is not an empty or recognised IS inventory database: {db_path}"
                )

            # Use SQLite's default rollback journal for a new database.
            # Keep schema creation in one transaction.
            con.executescript(
                "BEGIN;\n" + schema_sql
                + f"\nPRAGMA user_version = {SCHEMA_VERSION};\nCOMMIT;"
            )
            print(f"Initialised blank IS inventory database: {db_path}")
            print(f"Created {len(EXPECTED_TABLES)} operational input tables (schema v{SCHEMA_VERSION}).")
        finally:
            con.close()
    finally:
        release_lock(lock_file)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--db", required=True, choices=["IS_inventory_db"])
    args = parser.parse_args(argv)
    config = load_local_paths_config(Path("config") / "local_paths.yaml")
    resolved = resolve_db_path(args.profile, args.db, config)
    init_database(resolved.db_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
