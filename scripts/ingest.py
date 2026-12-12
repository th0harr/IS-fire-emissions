from __future__ import annotations

import argparse  # command-line argument parsing
from pathlib import Path  # safe file path handling on Windows
from pprint import pformat

# Uses db_lock.py for file locking (prevent simultaneous write)
from scripts.db_lock import acquire_lock, release_lock, DatabaseLockedError

# Import source_type ingester modules (add more later)
from scripts.path_config import load_local_paths_config, resolve_paths
from scripts.inventory import ingest_vocab
from scripts.inventory import ingest_item_resolution
from scripts.inventory import ingest_dwelling_survey


INGESTERS = {
    "vocab": ingest_vocab,
    "rules": ingest_item_resolution,
    "survey": ingest_dwelling_survey,
}


def _print_summary(summary) -> None:
    """Display either a mapping or a list of module-provided summaries."""
    if isinstance(summary, dict):
        for key, value in summary.items():
            print(f"  {key}: {pformat(value, sort_dicts=False)}")
    elif isinstance(summary, (list, tuple)):
        for entry in summary:
            _print_summary(entry)
    else:
        print(f"  {summary}")


def main(argv: list[str] | None = None) -> int:
    """
    Command-line entry point for the ingestion dispatcher.
    Resolves paths, plans ingestion/pruning, and applies changes under DB lock.
    """
    parser = argparse.ArgumentParser(
        prog="ingest",
        description="Ingest raw data into a configured SQLite database.",
    )

    parser.add_argument(
        "--profile",
        required=True,
        help="Profile name from config/local_paths.yaml (e.g. tom, sarka).",
    )

    parser.add_argument(
        "--db",
        required=True,
        help="Database handle from config/local_paths.yaml (e.g. IS_inventory_db).",
    )

    parser.add_argument(
        "--type",
        required=True,
        choices=sorted(INGESTERS.keys()),
        help="Raw data type to ingest (e.g. vocab, survey).",
    )

    # Two ingest methods: (i) all new files; OR (ii) a single specified file
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scan", action="store_true", help="Scan the raw directory and ingest all new files.")
    mode.add_argument("--file", type=str, help="Ingest a single file (full path).")

    # Will prune all items from a deleted source (easy method to correct invalid ingests)
    parser.add_argument(
        "--prune",
        action="store_true",
        help="Find DB sources whose raw file is missing from the raw folder or records no longer represented (add --apply to execute).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply ingestion and/or pruning; otherwise preview only.",
    )

    # Build ingest routine
    args = parser.parse_args(argv)

    ingester = INGESTERS[args.type]

    try:
        # Load config + resolve paths (from local_paths.yaml)
        config = load_local_paths_config(Path("config") / "local_paths.yaml")
        resolved = resolve_paths(args.profile, args.db, args.type, config)

        print("Resolved paths:")
        print(f"  DB HANDLE: {args.db}")
        print(f"  TYPE:      {args.type}")
        print(f"  DB:        {resolved.db_path}")
        print(f"  RAW:       {resolved.raw_dir}")

        if not resolved.db_path.exists():
            print("\nERROR: Database file does not exist at resolved path.")
            print("Initialise the database before running ingestion.")
            return 2  # Error code: incorrect usage / invalid invocation

        # Determine input files via ingester (type-specific)
        if args.file:  # Returns a single file path
            input_files = [Path(args.file)]
        else:
            # Ingester.scan_inputs returns a list[Path]
            input_files = ingester.scan_inputs(resolved.raw_dir)

        # Provide feedback on ingest method used
        print(f"\nMode: {'single file' if args.file else 'scan'}")
        print(f"Found {len(input_files)} input file(s).")

        # Applied runs plan and write under the same cooperative lock. This avoids
        # deciding which files are new against a potentially outdated database.
        lock = None
        try:
            if args.apply:
                purpose_bits = []
                if args.prune:
                    purpose_bits.append(f"prune {args.type}")
                purpose_bits.append(f"ingest {args.type}")
                lock = acquire_lock(resolved.db_path, purpose="; ".join(purpose_bits))
            _run_ingest(args, ingester, resolved, input_files)
        finally:
            if lock is not None:
                release_lock(lock)
    except DatabaseLockedError as exc:
        print("\nERROR:", exc)
        return 3
    except Exception as exc:
        print("\nERROR:", exc)
        return 2

    return 0


def _run_ingest(args, ingester, resolved, input_files) -> None:
    """Plan, preview and optionally apply actions via the five-function interface."""
    # Plan actions (read-only; under the lock for applied runs).
    # Compares raw files to DB to decide which are new (or changed).
    plan = ingester.plan(resolved.db_path, resolved.raw_dir, input_files)

    new_files = plan.get("new", [])
    already = plan.get("already_ingested", None)

    if already is not None:
        # The count is defined by the ingester (sources or records).
        print(f"\nAlready ingested ({args.type}): {already}")
    print(f"New files to ingest ({args.type}): {len(new_files)}")

    if new_files:
        print("\nWould ingest:")
        for p in new_files[:20]:
            print(f"  {p}")
        if len(new_files) > 20:
            print(f"  ... ({len(new_files) - 20} more)")

    # Optional module-specific details: SF modules may return a list of
    # summaries; canonical IS ingesters return a dictionary.
    if plan.get("details"):
        print("\nIngestion plan:")
        _print_summary(plan["details"])

    # Prune preview (read-only). Each ingester defines whether pruning applies.
    if args.prune:
        candidates = ingester.prune_preview(resolved.db_path, resolved.raw_dir)
        if isinstance(candidates, dict):
            print("\nPrune preview:")
            _print_summary(candidates)
            if candidates.get("error"):
                raise ValueError("Prune preview failed; no changes applied.")
        else:
            print(f"\nPrune candidates: {len(candidates)}")
            for c in candidates[:20]:
                print(f"  {c}")
            if len(candidates) > 20:
                print(f"  ... ({len(candidates) - 20} more)")

        if candidates and not args.apply:
            print("\nDry-run: nothing deleted (use --prune --apply to delete).")

    # APPLY section: destructive operations only occur under the caller's lock.
    if args.apply:
        if args.prune:
            pruned_summary = ingester.prune_apply(resolved.db_path, resolved.raw_dir)
            print("\nPrune applied:")
            _print_summary(pruned_summary)
        if new_files:
            ingest_summary = ingester.ingest_apply(resolved.db_path, resolved.raw_dir, new_files)
            print("\nIngest result:")
            _print_summary(ingest_summary)
        else:
            print("\nNo new or changed input files to ingest.")
    else:
        print("\nDry-run: database unchanged (use --apply to ingest).")


# Runs main() when executed directly, but does nothing if imported.
if __name__ == "__main__":
    raise SystemExit(main())
