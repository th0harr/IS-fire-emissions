"""Initialise the IS inventory database without ingesting any data.

Run from the project root:
    python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db

An empty v1 database is upgraded to v5. Existing v2/v3/v4 databases are
migrated transactionally: v2 renames materials.source to composition_source;
v3 removes duplicated input split fields from item_components_resolved;
v4 removes five derived survey fields and adds tyres_on_roof.
All rows and remaining values are preserved. Any existing survey rows must
be refreshed from the updated workbook to populate the new tyre observation.
Populated v1 databases require a separate migration and are not modified.
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from scripts.db_lock import acquire_lock, release_lock
from scripts.path_config import load_local_paths_config, resolve_db_path

SCHEMA_VERSION = 5

# Database schema (edit table definitions here).
SCHEMA_SQL = r"""
-- IS inventory input and item-resolution schema, version 5
-- No inventory observations or model outputs are populated by initialisation.

-- Source workbooks and their ingestion history
CREATE TABLE sources (
    source_id TEXT PRIMARY KEY NOT NULL,
    data_source_type TEXT NOT NULL,
    source_description TEXT,
    source_org TEXT,
    file_name TEXT,
    file_path TEXT,
    url TEXT,
    date_collected TEXT,
    date_imported_utc TEXT NOT NULL,
    notes TEXT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);
CREATE INDEX idx_sources_data_source_type ON sources(data_source_type);
CREATE UNIQUE INDEX idx_active_canonical_source ON sources(data_source_type)
    WHERE is_active = 1 AND data_source_type IN ('vocab', 'survey', 'resolution');

CREATE TABLE ingest_log (
    ingest_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    data_source_type TEXT,
    action TEXT,
    status TEXT,
    message TEXT,
    started_utc TEXT,
    finished_utc TEXT,
    rows_inserted INTEGER,
    rows_deleted INTEGER
);

-- Operational vocabulary. The `source` fields retain the workbook's citation text;
-- source_id identifies the actual ingested workbook rather than the literature.
CREATE TABLE literature_sources (
    citation_key TEXT PRIMARY KEY NOT NULL,
    author TEXT NOT NULL,
    year INTEGER,
    title TEXT NOT NULL,
    URL TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE materials (
    material_name TEXT PRIMARY KEY NOT NULL,
    material_description TEXT NOT NULL,
    density_kg_m3 REAL CHECK (density_kg_m3 > 0),
    kgC_kg REAL CHECK (kgC_kg BETWEEN 0 AND 1),
    ratio_fossil REAL CHECK (ratio_fossil BETWEEN 0 AND 1),
    ratio_biog REAL CHECK (ratio_biog BETWEEN 0 AND 1),
    density_basis TEXT,
    carbon_dry_kgC_kg REAL CHECK (carbon_dry_kgC_kg BETWEEN 0 AND 1),
    dry_matter_fraction REAL CHECK (dry_matter_fraction BETWEEN 0 AND 1),
    calorific_value_MJ_kg REAL CHECK (calorific_value_MJ_kg >= 0),
    calorific_value_basis TEXT,
    calorific_value_source TEXT,
    notes TEXT,
    composition_source TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE item_dictionary (
    item_name TEXT PRIMARY KEY NOT NULL,
    item_description TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('item_movable', 'item_fixed', 'item_fuel')),
    item_mass_kg REAL CHECK (item_mass_kg >= 0),
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('item', 'm2', 'm', 'L', 'kg')),
    source TEXT,
    notes TEXT,
    status TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id)
);

CREATE TABLE item_components (
    item_name TEXT NOT NULL REFERENCES item_dictionary(item_name) ON UPDATE CASCADE ON DELETE CASCADE,
    component_number INTEGER NOT NULL CHECK (component_number >= 1),
    component_name TEXT,
    material_name TEXT REFERENCES materials(material_name) ON UPDATE CASCADE,
    mass_contribution REAL CHECK (mass_contribution BETWEEN 0 AND 1),
    PRIMARY KEY (item_name, component_number)
);
CREATE INDEX idx_components_material ON item_components(material_name);

CREATE TABLE fixed_geometry (
    item_name TEXT PRIMARY KEY NOT NULL REFERENCES item_dictionary(item_name) ON UPDATE CASCADE ON DELETE CASCADE,
    material_name TEXT REFERENCES materials(material_name) ON UPDATE CASCADE,
    geometry_method TEXT,
    thickness_m REAL CHECK (thickness_m >= 0),
    coverage_fraction REAL CHECK (coverage_fraction BETWEEN 0 AND 1),
    stud_width_m REAL CHECK (stud_width_m >= 0),
    stud_depth_m REAL CHECK (stud_depth_m >= 0),
    reference_unit TEXT,
    source TEXT,
    notes TEXT
);

-- Survey inputs: preserve all 44 workbook columns plus internal provenance.
CREATE TABLE settlements (
    settlement_code TEXT PRIMARY KEY NOT NULL,
    settlement_name TEXT NOT NULL,
    UNIQUE (settlement_code, settlement_name)
);

CREATE TABLE dwelling_observations (
    dwelling_id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_row INTEGER NOT NULL CHECK (source_row >= 2),
    case_id TEXT NOT NULL UNIQUE CHECK (length(trim(case_id)) > 0),
    settlement_name TEXT NOT NULL,
    settlement_code TEXT NOT NULL,
    area_floor_m2 REAL CHECK (area_floor_m2 >= 0),
    wall_ext_area_m2 REAL CHECK (wall_ext_area_m2 >= 0),
    wall_int_area_m2 REAL CHECK (wall_int_area_m2 >= 0),
    wall_ext_cladding_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    wall_ext_frame_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    wall_int_cladding_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    wall_int_wooden_frame TEXT,
    floor_covering_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    roof_covering_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    roof_frame_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    tyres_roof_count INTEGER CHECK (tyres_roof_count >= 0),
    mattress_count INTEGER CHECK (mattress_count >= 0),
    mattress_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    wardrobe_count INTEGER CHECK (wardrobe_count >= 0),
    wardrobe_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    cupboard_count INTEGER CHECK (cupboard_count >= 0),
    cupboard_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    sofa_count INTEGER CHECK (sofa_count >= 0),
    sofa_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    table_count INTEGER CHECK (table_count >= 0),
    table_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    chair_count INTEGER CHECK (chair_count >= 0),
    chair_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    sideboard_count INTEGER CHECK (sideboard_count >= 0),
    sideboard_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    cooker_count INTEGER CHECK (cooker_count >= 0),
    cooker_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    bed_frame_count INTEGER CHECK (bed_frame_count >= 0),
    bed_frame_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    fridge_freezer_count INTEGER CHECK (fridge_freezer_count >= 0),
    tv_computer_count INTEGER CHECK (tv_computer_count >= 0),
    other_electrical_count INTEGER CHECK (other_electrical_count >= 0),
    cooking_energy_source TEXT,
    cooking_fuel_quantity REAL CHECK (cooking_fuel_quantity >= 0),
    heating_energy_source TEXT,
    heating_fuel_quantity REAL CHECK (heating_fuel_quantity >= 0),
    lighting_energy_source TEXT,
    lighting_fuel_quantity REAL CHECK (lighting_fuel_quantity >= 0),
    other_energy_source TEXT,
    other_fuel_quantity REAL CHECK (other_fuel_quantity >= 0),
    warning_codes TEXT,
    tyres_on_roof TEXT CHECK (tyres_on_roof IN ('yes', 'no')),
    UNIQUE (source_id, source_row),
    FOREIGN KEY (settlement_code, settlement_name)
        REFERENCES settlements(settlement_code, settlement_name) ON UPDATE CASCADE
);
CREATE INDEX idx_dwelling_source ON dwelling_observations(source_id);
CREATE INDEX idx_dwelling_settlement ON dwelling_observations(settlement_code);

-- Optional input tables, initially empty. Final rules to be agreed during modelling.
CREATE TABLE geometry_parameters (
    parameter_name TEXT PRIMARY KEY NOT NULL,
    value REAL NOT NULL,
    unit TEXT,
    source TEXT,
    notes TEXT
);

CREATE TABLE assumed_inventory (
    assumed_item_id INTEGER PRIMARY KEY,
    item_name TEXT NOT NULL REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    count_assumed REAL CHECK (count_assumed >= 0),
    dependency TEXT,
    dependency_type TEXT,
    dependency_quantifier REAL CHECK (dependency_quantifier >= 0),
    assumption_notes TEXT
);

-- Warning history. Retain case and source provenance when a dwelling is replaced.
CREATE TABLE warning_definitions (
    warning_code TEXT PRIMARY KEY NOT NULL,
    warning_category TEXT NOT NULL,
    warning_severity TEXT NOT NULL,
    warning_description TEXT NOT NULL
);

CREATE TABLE warnings (
    warning_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ingest_id INTEGER REFERENCES ingest_log(ingest_id) ON DELETE SET NULL,
    run_id TEXT,
    stage TEXT NOT NULL,
    dwelling_id INTEGER REFERENCES dwelling_observations(dwelling_id) ON DELETE SET NULL,
    case_id TEXT,
    source_id TEXT REFERENCES sources(source_id) ON DELETE SET NULL,
    source_row INTEGER,
    item_name TEXT,
    warning_category TEXT NOT NULL,
    warning_code TEXT NOT NULL REFERENCES warning_definitions(warning_code),
    warning_severity TEXT NOT NULL,
    warning_description TEXT NOT NULL,
    resolution TEXT
);
CREATE INDEX idx_warnings_dwelling ON warnings(dwelling_id);
CREATE INDEX idx_warnings_case ON warnings(case_id);
CREATE INDEX idx_warnings_code ON warnings(warning_code);


-- Resolution rules, ingested separately from the unmodified item definitions.
-- The proxy_name target depends on proxy_type and is validated during ingestion.
-- Volume and item splits are reserved for later resolver implementation.
CREATE TABLE item_resolution (
    resolution_id INTEGER PRIMARY KEY,
    item_name TEXT NOT NULL REFERENCES item_dictionary(item_name) ON UPDATE CASCADE ON DELETE CASCADE,
    proxy_type TEXT NOT NULL CHECK (proxy_type IN ('item', 'material')),
    proxy_name TEXT NOT NULL CHECK (length(trim(proxy_name)) > 0),
    split_basis TEXT NOT NULL CHECK (split_basis IN ('mass', 'calorific', 'volume', 'item')),
    split_fraction REAL NOT NULL CHECK (split_fraction BETWEEN 0 AND 1),
    source TEXT,
    notes TEXT,
    warning_code TEXT REFERENCES warning_definitions(warning_code),
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_row INTEGER NOT NULL CHECK (source_row >= 2),
    UNIQUE (item_name, proxy_type, proxy_name),
    UNIQUE (source_id, source_row),
    UNIQUE (item_name, resolution_id),
    CHECK (proxy_type <> 'item' OR proxy_name <> item_name)
);

-- Model-facing item properties per item_dictionary.reference_unit.
-- NULL means unresolved, not zero. A known incomplete modelled mass may be
-- retained with mass_is_complete = 0 (e.g. wood-only mass of mixed cladding).
-- Carbon and fire-load totals are NULL if they cannot be resolved completely;
-- known partial contributions are retained in item_components_resolved.
CREATE TABLE item_carbon_stock (
    item_name TEXT PRIMARY KEY NOT NULL REFERENCES item_dictionary(item_name) ON UPDATE CASCADE ON DELETE CASCADE,
    type TEXT NOT NULL CHECK (type IN ('item_movable', 'item_fixed', 'item_fuel')),
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('item', 'm2', 'm', 'L', 'kg')),
    density_kg_m3 REAL CHECK (density_kg_m3 > 0),
    mass_kg_per_reference_unit REAL CHECK (mass_kg_per_reference_unit >= 0),
    mass_is_complete INTEGER NOT NULL DEFAULT 0 CHECK (mass_is_complete IN (0, 1)),
    mass_resolution_method TEXT,
    calorific_value_MJ_kg REAL CHECK (calorific_value_MJ_kg >= 0),
    fire_load_MJ_per_reference_unit REAL CHECK (fire_load_MJ_per_reference_unit >= 0),
    carbon_total_kg REAL CHECK (carbon_total_kg >= 0),
    carbon_fossil_kg REAL CHECK (carbon_fossil_kg >= 0),
    carbon_biog_kg REAL CHECK (carbon_biog_kg >= 0),
    resolution_status TEXT NOT NULL CHECK (resolution_status IN ('direct', 'assumed', 'unresolved')),
    resolution_method TEXT,
    resolution_notes TEXT,
    warning_codes TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    resolution_source_id TEXT REFERENCES sources(source_id),
    CHECK (mass_is_complete = 0 OR mass_kg_per_reference_unit IS NOT NULL)
);

-- Audit trail for the resolved item: one row per direct component or proxy
-- contribution. Item proxies can retain their aggregated properties without
-- inventing a material name or a hypothetical component breakdown.
-- Only the resolved mass fraction is stored here; input fractions and split
-- bases are available through the original component or resolution rule FK.
CREATE TABLE item_components_resolved (
    item_name TEXT NOT NULL REFERENCES item_carbon_stock(item_name) ON UPDATE CASCADE ON DELETE CASCADE,
    component_number INTEGER NOT NULL CHECK (component_number >= 1),
    input_component_number INTEGER,
    resolution_id INTEGER,
    component_name TEXT,
    material_name TEXT REFERENCES materials(material_name) ON UPDATE CASCADE,
    mass_fraction REAL CHECK (mass_fraction BETWEEN 0 AND 1),
    density_kg_m3 REAL CHECK (density_kg_m3 > 0),
    mass_kg_per_reference_unit REAL CHECK (mass_kg_per_reference_unit >= 0),
    calorific_value_MJ_kg REAL CHECK (calorific_value_MJ_kg >= 0),
    fire_load_MJ_per_reference_unit REAL CHECK (fire_load_MJ_per_reference_unit >= 0),
    kgC_kg REAL CHECK (kgC_kg BETWEEN 0 AND 1),
    ratio_fossil REAL CHECK (ratio_fossil BETWEEN 0 AND 1),
    ratio_biog REAL CHECK (ratio_biog BETWEEN 0 AND 1),
    carbon_total_kg REAL CHECK (carbon_total_kg >= 0),
    carbon_fossil_kg REAL CHECK (carbon_fossil_kg >= 0),
    carbon_biog_kg REAL CHECK (carbon_biog_kg >= 0),
    notes TEXT,
    PRIMARY KEY (item_name, component_number),
    FOREIGN KEY (item_name, input_component_number)
        REFERENCES item_components(item_name, component_number) ON UPDATE CASCADE,
    FOREIGN KEY (item_name, resolution_id)
        REFERENCES item_resolution(item_name, resolution_id) ON UPDATE CASCADE,
    CHECK (input_component_number IS NULL OR resolution_id IS NULL)
);
"""

# Reverse dependency order, used only to rebuild a verified empty v1 database.
V1_DROP_ORDER = (
    "warnings", "warning_definitions", "assumed_inventory",
    "geometry_parameters", "dwelling_observations", "settlements",
    "fixed_geometry", "item_components", "item_dictionary", "materials",
    "literature_sources", "ingest_log", "sources",
)
EXPECTED_TABLES = set(V1_DROP_ORDER) | {
    "item_resolution", "item_carbon_stock", "item_components_resolved",
}


def execute_schema(con: sqlite3.Connection, schema_sql: str) -> None:
    """Execute complete SQL statements inside the caller's transaction.

    Unlike executescript(), this does not implicitly commit a pending transaction.
    """
    statement = ""
    for line in schema_sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            con.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete SQL statement at end of SCHEMA_SQL")


def init_database(sqlite_path: str | Path) -> None:
    """Create v5 or migrate a recognised database; never erase populated data."""
    db_path = Path(sqlite_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = acquire_lock(db_path, purpose="Initialise IS inventory database")
    try:
        con = sqlite3.connect(db_path)
        try:
            con.execute("PRAGMA foreign_keys = ON;")
            con.execute("BEGIN IMMEDIATE;")
            objects = con.execute("""
                SELECT name, type FROM sqlite_master
                WHERE name NOT LIKE 'sqlite_%'
            """).fetchall()
            tables = {name for name, kind in objects if kind == "table"}
            version = con.execute("PRAGMA user_version;").fetchone()[0]
            upgrading = False

            if objects or version:
                if EXPECTED_TABLES == tables and version == SCHEMA_VERSION:
                    con.rollback()
                    print(f"IS inventory schema already initialised: {db_path}")
                    print("No changes made.")
                    return

                # Apply any outstanding migrations in one transaction.
                # Keep all rows and provenance intact; remove only the
                # redundant input fields agreed for each schema revision.
                if version in (2, 3, 4) and tables == EXPECTED_TABLES:
                    if sqlite3.sqlite_version_info < (3, 35, 0):
                        raise RuntimeError("The v5 migration requires SQLite 3.35 or newer; no changes made.")
                    if version == 2:
                        columns = {row[1] for row in con.execute("PRAGMA table_info(materials)")}
                        if "source" not in columns or "composition_source" in columns:
                            raise RuntimeError("Unexpected v2 materials columns; no changes made.")
                        con.execute("ALTER TABLE materials RENAME COLUMN source TO composition_source")
                    if version <= 3:
                        # v3 -> v4: original split fields remain in the input tables.
                        columns = {row[1] for row in con.execute(
                            "PRAGMA table_info(item_components_resolved)")}
                        if not {"split_basis", "split_fraction", "mass_fraction"} <= columns:
                            raise RuntimeError("Unexpected resolved component columns; no changes made.")
                        con.execute("ALTER TABLE item_components_resolved DROP COLUMN split_basis")
                        con.execute("ALTER TABLE item_components_resolved DROP COLUMN split_fraction")
                    # v4 -> v5: keep the wide survey staging table, removing
                    # derived mappings and restoring the observed tyre flag.
                    derived_fields = (
                        "wall_int_frame_item_name", "cooking_fuel_item_name",
                        "heating_fuel_item_name", "lighting_fuel_item_name",
                        "other_fuel_item_name",
                    )
                    columns = {row[1] for row in con.execute(
                        "PRAGMA table_info(dwelling_observations)")}
                    if not set(derived_fields) <= columns or "tyres_on_roof" in columns:
                        raise RuntimeError("Unexpected dwelling survey columns; no changes made.")
                    for field in derived_fields:
                        con.execute(f'ALTER TABLE dwelling_observations DROP COLUMN "{field}"')
                    con.execute("""
                        ALTER TABLE dwelling_observations ADD COLUMN tyres_on_roof TEXT
                        CHECK (tyres_on_roof IN ('yes', 'no'))
                    """)
                    survey_rows_exist = con.execute(
                        "SELECT 1 FROM dwelling_observations LIMIT 1"
                    ).fetchone() is not None
                    if con.execute("PRAGMA foreign_key_check").fetchone() is not None:
                        raise RuntimeError("Foreign key check failed during migration.")
                    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                    con.commit()
                    print(f"Migrated IS inventory database from v{version} to v{SCHEMA_VERSION}: {db_path}")
                    if survey_rows_exist:
                        print("Existing survey rows retained; reingest the updated dwelling_survey.xlsx "
                              "to populate tyres_on_roof and refresh tyre quantities.")
                    return

                # Only the known v1 table set, without custom views/triggers,
                # is eligible for the blank-database upgrade.
                if (version != 1 or tables != set(V1_DROP_ORDER)
                        or any(kind not in ("table", "index") for _, kind in objects)):
                    raise RuntimeError(f"Unrecognised IS inventory database schema: {db_path}")

                populated = [table for table in V1_DROP_ORDER if con.execute(
                    f'SELECT 1 FROM "{table}" LIMIT 1'
                ).fetchone() is not None]
                if populated:
                    raise RuntimeError(
                        "Cannot upgrade a populated v1 database automatically. "
                        "No changes made. Non-empty tables: " + ", ".join(populated)
                    )
                for table in V1_DROP_ORDER:
                    con.execute(f'DROP TABLE "{table}"')
                upgrading = True

            # Schema creation and the empty-v1 upgrade are transactional.
            execute_schema(con, SCHEMA_SQL)
            actual_tables = {row[0] for row in con.execute("""
                SELECT name FROM sqlite_master WHERE type = 'table'
                AND name NOT LIKE 'sqlite_%'
            """)}
            if actual_tables != EXPECTED_TABLES:
                raise RuntimeError("Embedded SCHEMA_SQL does not match the expected v5 table set.")
            if con.execute("PRAGMA foreign_key_check;").fetchone() is not None:
                raise RuntimeError("Foreign key check failed during initialisation.")
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
            con.commit()
            if upgrading:
                print(f"Upgraded blank IS inventory database from v1 to v5: {db_path}")
            else:
                print(f"Initialised blank IS inventory database: {db_path}")
            print(f"Created {len(EXPECTED_TABLES)} empty input and item-resolution tables (schema v{SCHEMA_VERSION}).")
        except Exception:
            con.rollback()
            raise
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
