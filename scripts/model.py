# scripts/model.py
"""
Command-line dispatcher for modelling routines that build or replace derived
SQLite tables. Adapted from the SF dispatcher; reporting remains separate.

Current model types
-------------------
* resolve_items:
    Resolve item reference masses, material contributions and carbon stocks.

Examples
--------
    python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items
    python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items --apply
"""

from __future__ import annotations

import argparse
from pathlib import Path

from scripts.db_lock import DatabaseLockedError
from scripts.inventory.resolve_item_properties import resolve_item_properties
from scripts.path_config import load_local_paths_config, resolve_db_path


# Registry of modelling actions. Adding a model here makes its key available
# under --type. All registered builders currently accept db_path and apply.
MODELLERS = {
    "resolve_items": resolve_item_properties,
}


def main(argv: list[str] | None = None) -> int:
    """Resolve a configured database path and run one modelling build.

    The selected build function is responsible for its own transaction and any
    database file lock that it requires.
    """
    parser = argparse.ArgumentParser(
        prog="model",
        description="Build derived modelling tables in a configured SQLite database.",
    )

    parser.add_argument(
        "--profile",
        required=True,
        help="Profile name from config/local_paths.yaml, for example tom.",
    )

    parser.add_argument(
        "--db",
        required=True,
        help="Database handle from config/local_paths.yaml, for example IS_inventory_db.",
    )

    parser.add_argument(
        "--type",
        required=True,
        choices=sorted(MODELLERS.keys()),
        help="Modelling action to run.",
    )

    # Adopt the SF fire-event resolver's preview/apply convention.
    parser.add_argument(
        "--apply", action="store_true",
        help="Write derived tables. Without this flag, preview without writing.",
    )

    args = parser.parse_args(argv)
    modeller = MODELLERS[args.type]

    try:
        # Resolve the database handle through the shared local path configuration.
        config = load_local_paths_config(Path("config") / "local_paths.yaml")
        resolved = resolve_db_path(args.profile, args.db, config)

        print("Resolved paths:")
        print(f"  DB HANDLE: {args.db}")
        print(f"  TYPE:      {args.type}")
        print(f"  DB:        {resolved.db_path}")

        if not resolved.db_path.exists():
            print("\nERROR: Database file does not exist at the resolved path.")
            print("Initialise the database before running the modelling build.")
            return 2

        summary = modeller(resolved.db_path, apply=args.apply)

    except DatabaseLockedError as exc:
        print("\nERROR:", exc)
        return 3
    except Exception as exc:
        print("\nERROR:", exc)
        return 3

    print("\nModel applied successfully:" if args.apply else
          "\nModel preview (database unchanged):")

    # Generic SF summary printer; individual builders return descriptive keys.
    for key, value in summary.items():
        print(f"  {key}: {value}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
