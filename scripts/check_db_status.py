"""Read-only status check for the IS inventory database."""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path
from scripts.path_config import load_local_paths_config, resolve_db_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--db", required=True, choices=["IS_inventory_db"])
    args = parser.parse_args(argv)
    config = load_local_paths_config(Path("config") / "local_paths.yaml")
    db = resolve_db_path(args.profile, args.db, config).db_path
    print(f"DB path: {db}")
    if not db.is_file():
        print("Database does not exist.")
        return 2
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        print("Schema version:", con.execute("PRAGMA user_version").fetchone()[0])
        tables = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        print("Table row counts:")
        for (name,) in tables:
            quoted = '"' + name.replace('"', '""') + '"'
            print(f"  {name}: {con.execute(f'SELECT COUNT(*) FROM {quoted}').fetchone()[0]}")
        integrity = [r[0] for r in con.execute("PRAGMA integrity_check")]
        violations = con.execute("PRAGMA foreign_key_check").fetchall()
        print("Integrity check:", "; ".join(integrity))
        print("Foreign key violations:", len(violations))
        return 0 if integrity == ["ok"] and not violations else 1
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
