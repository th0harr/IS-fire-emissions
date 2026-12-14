"""Build the simple IS whole-dwelling emissions model.

Retain the SF allocation of work: fire_model_io reads validated stock results,
emission_parameters supplies assumptions, fire_species_model calculates gases,
and this runner owns provenance and persistence. The IS demonstration has no
fire-event database. A generated JSON snapshot replaces SF result-table writes;
the report reads that snapshot without recalculating the model.

Without apply=True this function previews results through a read-only database
connection and creates no files. Apply registers the code-defined references in
the existing literature catalogue, then atomically replaces the generated JSON
snapshot. Inventory inputs and calculated carbon/fuel results are preserved.
The JSON is a model output, not a parameter input to edit by hand.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from typing import Any
import uuid

from scripts.db_lock import acquire_lock, release_lock
from scripts.ingest_utils import db_connect
from scripts.fire.emission_parameters import (
    get_emission_scenarios, parameter_signature, scenario_records,
)
from scripts.fire.emission_literature import (
    sync_emission_literature, validate_emission_literature,
)
from scripts.fire.fire_model_io import load_inventory_carbon_snapshot
from scripts.fire.fire_species_model import calculate_fire_emissions


FORMAT_VERSION = 2
MODEL_METHOD_VERSION = "1"
BUILD_HINT = (
    "Run python -m scripts.model --profile <profile> --db <db> "
    "--type fire_emissions --apply, then rerun the report."
)


def default_emissions_path(db_path: str | Path) -> Path:
    """One generated result per SQLite file; no local-path config changes."""
    database = Path(db_path).resolve()
    return database.parent / "model_outputs" / f"{database.stem}_fire_emissions.json"


def _digest(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _stock_signature(snapshot: dict) -> str:
    return _digest({
        **{key: snapshot[key] for key in ("item_rows", "scope_rows", "settlement_labels")},
        "surveyed_dwellings": snapshot["metadata"]["surveyed_dwellings"],
        "resolved_dwellings": snapshot["metadata"]["resolved_dwellings"],
    })


def _input_signature(stock_signature: str, parameters: str, dwellings: int) -> str:
    return _digest({"method_version": MODEL_METHOD_VERSION,
                    "stock_signature": stock_signature,
                    "parameter_signature": parameters,
                    "affected_dwellings": dwellings})


def _validate_dwelling_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("The assumed number of affected dwellings must be a positive integer.")
    return value


def _connect_read_only(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def prepare_fire_emissions(conn: sqlite3.Connection, *, db_path: str | Path,
                           affected_dwellings: int = 1) -> dict:
    """Prepare an in-memory model snapshot using the current SQL read snapshot."""
    count = _validate_dwelling_count(affected_dwellings)
    scenarios = get_emission_scenarios()
    source = load_inventory_carbon_snapshot(conn)
    calculated = calculate_fire_emissions(
        source["item_rows"], source["scope_rows"],
        scenarios=scenarios, affected_dwellings=count,
    )
    parameters = parameter_signature(scenarios)
    stock_signature = _stock_signature(source)
    signature = _input_signature(stock_signature, parameters, count)
    build_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    metadata = {
        **source["metadata"],
        "model_name": "Informal Settlements whole-dwelling CO2 scenarios",
        "model_type": "fire_emissions",
        "output_type": "emissions",
        "model_method_version": MODEL_METHOD_VERSION,
        "source_database": str(Path(db_path).resolve()),
        "build_id": build_id,
        "created_at_utc": created_at,
        "input_signature": signature,
        "source_stock_signature": stock_signature,
        "parameter_signature": parameters,
        "affected_dwellings": count,
        "CO_status": "not_estimated",
        "literature_catalogue": "literature_sources",
        "citation_convention": (
            "Parameter citation_key values refer to literature_sources; "
            "the catalogue URL field retains the canonical DOI link."
        ),
        "result_basis": "expected emissions per representative dwelling under each stated scenario",
        "event_basis": (
            "Hypothetical event involving the specified number of representative dwellings "
            "from each displayed group. This count is not the survey sample size or an observed event count."
        ),
        "uncertainty_type": "sensitivity scenarios; not confidence or prediction intervals",
        "validation": (
            "Stored PMF-derived carbon results validated against their current input signature, "
            "coverage, sample counts and carbon balance. Scenario calculations preserve valid "
            "zero quantities and undefined values. Inventory inputs and calculated "
            "carbon/fuel results are unchanged; apply only registers source references."
        ),
    }
    provenance = list(source["metadata"].get("output_provenance", []))
    provenance.append({"output_type": "emissions", "build_id": build_id,
                       "created_at_utc": created_at, "input_signature": signature})
    metadata["output_provenance"] = provenance
    metadata["output_statuses"] = {
        **source["metadata"].get("output_statuses", {}),
        "dwelling_item_emissions": dict(Counter(row["result_status"] for row in calculated["item_rows"])),
        "dwelling_emissions": dict(Counter(row["result_status"] for row in calculated["scope_rows"])),
    }
    result = {
        "format_version": FORMAT_VERSION,
        "metadata": metadata,
        "scenario_records": scenario_records(scenarios),
        "affected_dwellings": count,
        "settlement_labels": source["settlement_labels"],
        **calculated,
    }
    result["result_signature"] = _digest(result)
    return result


def _write_snapshot(path: Path, result: dict) -> None:
    """Publish only a complete JSON result, leaving any previous result intact on failure."""
    payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=path.parent, prefix=path.stem + "_",
                                         suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def build_fire_emissions(db_path: str | Path, *, apply: bool = False,
                         affected_dwellings: int = 1) -> dict:
    """Preview, or register references and save the generated model output.

    Catalogue changes commit before publishing JSON so a new result never
    points to references whose transaction failed. If JSON publication fails,
    the previous JSON is preserved; successfully committed reference records
    remain available and the command can safely be repeated.
    """
    _validate_dwelling_count(affected_dwellings)
    db_path = Path(db_path).resolve()
    path = default_emissions_path(db_path)
    catalogue = {"database_changed": False, "literature_rows_inserted": 0,
                 "literature_rows_updated": 0, "source_rows_changed": 0}
    if apply:
        lock = acquire_lock(db_path, purpose="Build emissions and register source references")
        try:
            with closing(db_connect(db_path)) as conn:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    result = prepare_fire_emissions(
                        conn, db_path=db_path, affected_dwellings=affected_dwellings,
                    )
                    catalogue = sync_emission_literature(conn)
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
            _write_snapshot(path, result)
        finally:
            release_lock(lock)
    else:
        with closing(_connect_read_only(db_path)) as conn:
            conn.execute("BEGIN")
            result = prepare_fire_emissions(
                conn, db_path=db_path, affected_dwellings=affected_dwellings,
            )
    pooled = [row for row in result["scope_rows"]
              if row["settlement_code"] is None and row["inventory_scope"] == "whole_dwelling"]
    return {
        "model_type": "fire_emissions",
        "species": "CO2 (CO is not estimated)",
        "scenarios": ", ".join(record["scenario"] for record in result["scenario_records"]),
        "build_id": result["metadata"]["build_id"],
        "input_signature": result["metadata"]["input_signature"],
        "source_carbon_build_id": result["metadata"]["source_build_id"],
        "parameter_signature": result["metadata"]["parameter_signature"],
        "assumed_affected_dwellings": affected_dwellings,
        "item_scenario_rows": len(result["item_rows"]),
        "scope_scenario_rows": len(result["scope_rows"]),
        "database_changed": catalogue["database_changed"],
        "inventory_results_changed": False,
        "literature_rows_inserted": catalogue["literature_rows_inserted"],
        "literature_rows_updated": catalogue["literature_rows_updated"],
        "literature_source_rows_changed": catalogue["source_rows_changed"],
        "result_file": str(path),
        "result_file_written": apply,
        **{
            f"pooled_{row['scenario']}_CO2": {
                "expected_total_CO2_kg_per_dwelling": row["expected_total_CO2_kg"],
                "expected_fossil_CO2_kg_per_dwelling": row["expected_fossil_CO2_kg"],
                "expected_biog_CO2_kg_per_dwelling": row["expected_biog_CO2_kg"],
                "hypothetical_event_total_CO2_kg": row["event_total_CO2_kg"],
                "result_status": row["result_status"],
            } for row in pooled
        },
    }


def load_fire_emissions(conn: sqlite3.Connection, db_path: str | Path) -> dict:
    """Load a current result for reporting; never rerun the emissions calculation."""
    path = default_emissions_path(db_path)
    if not path.is_file():
        raise ValueError(f"No generated emissions results found at {path}. {BUILD_HINT}")
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(result, dict) or result.get("format_version") != FORMAT_VERSION:
            raise ValueError("Unsupported emissions result format.")
        saved_digest = result.get("result_signature")
        unsigned = {key: value for key, value in result.items() if key != "result_signature"}
        if saved_digest != _digest(unsigned):
            raise ValueError("The emissions result contents do not match their saved signature.")
        metadata = result["metadata"]
        count = _validate_dwelling_count(result["affected_dwellings"])
        scenarios = get_emission_scenarios()
        parameters = parameter_signature(scenarios)
        if metadata["parameter_signature"] != parameters or result["scenario_records"] != scenario_records(scenarios):
            raise ValueError("The emissions assumptions have changed since the result was built.")
        if metadata["model_method_version"] != MODEL_METHOD_VERSION:
            raise ValueError("The emissions method has changed since the result was built.")
        validate_emission_literature(conn)
        source = load_inventory_carbon_snapshot(conn)
        stock_signature = _stock_signature(source)
        if metadata["source_stock_signature"] != stock_signature:
            raise ValueError("Stored emissions are stale: the carbon-stock snapshot or its labels have changed.")
        if metadata["input_signature"] != _input_signature(stock_signature, parameters, count):
            raise ValueError("Stored emissions have inconsistent input provenance.")
        if len(result["item_rows"]) != len(source["item_rows"]) * len(scenarios) or len(result["scope_rows"]) != len(source["scope_rows"]) * len(scenarios):
            raise ValueError("Stored emissions have incomplete result coverage.")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Cannot use generated emissions results: {exc} {BUILD_HINT}") from exc
    metadata["emissions_result_file"] = str(path)
    metadata["emissions_validation"] = (
        "Generated result signature checked. Source carbon results match the current PMFs, "
        "reference properties and saved stock snapshot; the saved emissions assumptions "
        "match the current parameter module. Citation keys resolve to the existing "
        "literature catalogue. No model results recalculated or written."
    )
    return result
