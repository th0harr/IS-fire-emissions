# scripts/model.py
"""
Command-line dispatcher for derived inventory tables and emissions snapshots.
Adapted from the SF dispatcher; reporting remains separate.

Current model types
-------------------
* resolve_items:
    Resolve item reference masses, material contributions and carbon stocks.
* resolve_dwellings:
    Resolve geometry, inventory quantities and category eligibility.
* inventory:
    Build empirical item-quantity and dwelling-geometry PMFs and summaries.
* dwelling_outputs:
    Build all registered PMF-derived intermediate outputs in one transaction.
* carbon_stock / fuel_load:
    Build only the selected intermediate output family.
* fire_emissions:
    Read stored dwelling carbon stocks and prepare CO2 sensitivity scenarios.
    --apply registers source references and saves a generated JSON model result.
    Inventory data and calculated carbon/fuel results are preserved.

Examples
--------
    python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items
    python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items --apply
    python -m scripts.model --profile tom --db IS_inventory_db --type inventory --apply
    python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs --apply
    python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply
"""

from __future__ import annotations

import argparse
from functools import partial
from pathlib import Path

from scripts.db_lock import DatabaseLockedError
from scripts.inventory.resolve_item_properties import resolve_item_properties
from scripts.inventory.resolve_dwelling_properties import resolve_dwelling_properties
from scripts.inventory.build_inventory_distributions import build_inventory_distributions
from scripts.inventory.build_dwelling_outputs import OUTPUT_BUILDERS, build_dwelling_outputs
from scripts.fire.build_fire_emissions import build_fire_emissions
from scripts.path_config import load_local_paths_config, resolve_db_path


# Registry of modelling actions. Adding a model here makes its key available
# under --type. All registered builders currently accept db_path and apply.
MODELLERS = {
    "resolve_items": resolve_item_properties,
    "resolve_dwellings": resolve_dwelling_properties,
    "inventory": build_inventory_distributions,
    "dwelling_outputs": build_dwelling_outputs,
    "fire_emissions": build_fire_emissions,
}
# Adding an output module to OUTPUT_BUILDERS automatically exposes its name.
# Numerical methods, transactions and writes remain outside this thin CLI.
MODELLERS.update({
    name: partial(build_dwelling_outputs, outputs=(name,))
    for name in OUTPUT_BUILDERS
})


def main(argv: list[str] | None = None) -> int:
    """Resolve a configured database path and run one modelling build.

    The selected build function is responsible for its own transaction and any
    database file lock that it requires.
    """
    parser = argparse.ArgumentParser(
        prog="model",
        description="Build derived inventory tables or a generated emissions snapshot.",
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
        help="Save model results (database tables, or an emissions JSON snapshot). Without it, preview without writing.",
    )
    parser.add_argument(
        "--dwellings", type=int, default=None,
        help="Assumed positive number of affected dwellings for fire_emissions only. Default: 1. Per-dwelling outputs remain unchanged.",
    )

    # Optional dwelling inclusion policies; all underlying contributions and
    # category-specific eligibility flags are retained regardless of these.
    parser.add_argument("--include_zero_areas", action="store_true",
                        help="Retain zero/missing-floor-area dwellings in the whole-dwelling output.")
    parser.add_argument("--include_zero_items", action="store_true",
                        help="Retain dwellings without positive movable item counts.")
    parser.add_argument("--include_all", action="store_true",
                        help="Override all optional dwelling rule-driven exclusions.")

    args = parser.parse_args(argv)
    modeller = MODELLERS[args.type]
    options = {}
    if args.type == "resolve_dwellings":
        options = dict(include_zero_areas=args.include_zero_areas,
                       include_zero_items=args.include_zero_items, include_all=args.include_all)
    elif args.include_zero_areas or args.include_zero_items or args.include_all:
        parser.error("Dwelling inclusion flags require --type resolve_dwellings.")
    if args.dwellings is not None and args.type != "fire_emissions":
        parser.error("--dwellings requires --type fire_emissions.")
    if args.type == "fire_emissions":
        if args.dwellings is not None and args.dwellings < 1:
            parser.error("--dwellings must be a positive integer.")
        options["affected_dwellings"] = args.dwellings if args.dwellings is not None else 1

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

        summary = modeller(resolved.db_path, apply=args.apply, **options)

    except DatabaseLockedError as exc:
        print("\nERROR:", exc)
        return 3
    except Exception as exc:
        print("\nERROR:", exc)
        return 3

    if args.type == "fire_emissions" and args.apply:
        print("\nEmissions model saved successfully (inventory results unchanged):")
    else:
        print("\nModel applied successfully:" if args.apply else
              "\nModel preview (database unchanged):")

    # Generic SF summary printer; individual builders return descriptive keys.
    for key, value in summary.items():
        print(f"  {key}: {value}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
