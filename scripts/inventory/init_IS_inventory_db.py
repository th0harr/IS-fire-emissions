"""Initialise the IS inventory database without ingesting any data.

Run from the project root:
    python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db

An empty v1 database is upgraded to v8. Recognised v2-v7 databases
are migrated transactionally, preserving existing rows and retained fields.
Schema v8 adds PMF-derived representative-dwelling carbon and fuel-load outputs.
The four new result tables start empty; calculation builders populate them later.
Populated v1 databases require a separate migration and are not modified.
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from scripts.db_lock import acquire_lock, release_lock
from scripts.path_config import load_local_paths_config, resolve_db_path

SCHEMA_VERSION = 8

# Database schema (edit table definitions here).
SCHEMA_SQL = r"""
-- IS inventory input and item-resolution schema, version 8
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
    WHERE is_active = 1 AND data_source_type IN ('vocab', 'survey', 'resolution', 'dwelling_resolution');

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
    citation TEXT,
    notes TEXT,
    source_id TEXT REFERENCES sources(source_id),
    source_row INTEGER CHECK (source_row >= 2)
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
CREATE TABLE item_resolution_rules (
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
        REFERENCES item_resolution_rules(item_name, resolution_id) ON UPDATE CASCADE,
    CHECK (input_component_number IS NULL OR resolution_id IS NULL)
);
"""

# New v6 tables, also used by the v5-to-v6 migration.
DWELLING_SCHEMA_SQL = r"""
-- Dwelling rules are staged from IS_dwelling_resolutions.xlsx. The three
-- worksheets share common fields and keep their specific inputs in child tables.
CREATE TABLE dwelling_resolution_rules (
    rule_id TEXT PRIMARY KEY NOT NULL,
    rule_category TEXT NOT NULL CHECK (rule_category IN ('geometry', 'inventory', 'fuel')),
    data_issue TEXT,
    resolution_method TEXT NOT NULL,
    warning_code TEXT REFERENCES warning_definitions(warning_code),
    exclude_from_model_default INTEGER NOT NULL DEFAULT 0 CHECK (exclude_from_model_default IN (0, 1)),
    exclusion_scope TEXT CHECK (exclusion_scope IN ('dwelling', 'item')),
    exclude_from_category_statistics INTEGER NOT NULL DEFAULT 0 CHECK (exclude_from_category_statistics IN (0, 1)),
    item_category TEXT NOT NULL CHECK (item_category IN ('item_fixed', 'item_movable', 'item_fuel')),
    citation TEXT,
    notes TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_row INTEGER NOT NULL CHECK (source_row >= 2),
    UNIQUE (source_id, rule_category, source_row),
    CHECK (exclude_from_model_default = 0 OR exclusion_scope IS NOT NULL)
);
CREATE TABLE dwelling_geometry_rules (
    rule_id TEXT PRIMARY KEY NOT NULL REFERENCES dwelling_resolution_rules(rule_id) ON UPDATE CASCADE ON DELETE CASCADE,
    survey_field TEXT NOT NULL
);
CREATE TABLE dwelling_inventory_rules (
    rule_id TEXT PRIMARY KEY NOT NULL REFERENCES dwelling_resolution_rules(rule_id) ON UPDATE CASCADE ON DELETE CASCADE,
    survey_field TEXT NOT NULL,
    proxy_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE
);
CREATE TABLE dwelling_fuel_rules (
    rule_id TEXT PRIMARY KEY NOT NULL REFERENCES dwelling_resolution_rules(rule_id) ON UPDATE CASCADE ON DELETE CASCADE,
    survey_field TEXT NOT NULL,
    parameter_or_mapping TEXT
);
CREATE TABLE energy_source_mapping (
    energy_source TEXT PRIMARY KEY NOT NULL,
    item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    mapping_status TEXT NOT NULL CHECK (mapping_status IN ('mapped', 'no_stored_fuel', 'unresolved')),
    warning_code TEXT REFERENCES warning_definitions(warning_code),
    notes TEXT,
    citation TEXT,
    source_id TEXT NOT NULL REFERENCES sources(source_id),
    source_row INTEGER NOT NULL CHECK (source_row >= 2),
    UNIQUE (source_id, source_row),
    CHECK ((mapping_status = 'mapped' AND item_name IS NOT NULL) OR
           (mapping_status <> 'mapped' AND item_name IS NULL))
);

-- Current resolved snapshot: retain all dwellings, even if excluded from a
-- particular model output. Eligibility is independent for each category.
CREATE TABLE dwelling_resolved (
    dwelling_id INTEGER PRIMARY KEY REFERENCES dwelling_observations(dwelling_id) ON DELETE CASCADE,
    case_id TEXT NOT NULL UNIQUE,
    settlement_code TEXT NOT NULL REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    area_floor_m2 REAL CHECK (area_floor_m2 >= 0),
    wall_ext_area_m2 REAL CHECK (wall_ext_area_m2 >= 0),
    wall_int_area_m2 REAL CHECK (wall_int_area_m2 >= 0),
    roof_area_m2 REAL CHECK (roof_area_m2 >= 0),
    wall_int_wooden_frame INTEGER CHECK (wall_int_wooden_frame IN (0, 1)),
    tyres_on_roof INTEGER CHECK (tyres_on_roof IN (0, 1)),
    eligible_fixed INTEGER NOT NULL CHECK (eligible_fixed IN (0, 1)),
    eligible_movable INTEGER NOT NULL CHECK (eligible_movable IN (0, 1)),
    eligible_fuel INTEGER NOT NULL CHECK (eligible_fuel IN (0, 1)),
    omit_from_model_default INTEGER NOT NULL DEFAULT 0 CHECK (omit_from_model_default IN (0, 1)),
    omit_from_model INTEGER NOT NULL DEFAULT 0 CHECK (omit_from_model IN (0, 1)),
    warning_codes TEXT,
    resolution_source_id TEXT NOT NULL REFERENCES sources(source_id),
    run_id TEXT NOT NULL
);
CREATE INDEX idx_dwelling_resolved_settlement ON dwelling_resolved(settlement_code);

-- Normalised quantities with a single authoritative resolved value. NULL item
-- or quantity permits an unquantifiable contribution to remain auditable.
CREATE TABLE dwelling_inventory_resolved (
    inventory_id INTEGER PRIMARY KEY,
    dwelling_id INTEGER NOT NULL REFERENCES dwelling_resolved(dwelling_id) ON DELETE CASCADE,
    item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    item_category TEXT NOT NULL CHECK (item_category IN ('item_fixed', 'item_movable', 'item_fuel')),
    inventory_role TEXT NOT NULL,
    quantity REAL CHECK (quantity >= 0),
    reference_unit TEXT CHECK (reference_unit IN ('item', 'm2', 'm', 'L', 'kg')),
    energy_uses TEXT,
    resolution_method TEXT NOT NULL,
    rule_id TEXT REFERENCES dwelling_resolution_rules(rule_id) ON UPDATE CASCADE,
    resolution_notes TEXT,
    warning_codes TEXT,
    omit_from_model_default INTEGER NOT NULL DEFAULT 0 CHECK (omit_from_model_default IN (0, 1)),
    omit_from_model INTEGER NOT NULL DEFAULT 0 CHECK (omit_from_model IN (0, 1)),
    UNIQUE (inventory_id, dwelling_id),
    CHECK (item_name IS NULL OR reference_unit IS NOT NULL)
);
CREATE INDEX idx_dwelling_inventory_dwelling ON dwelling_inventory_resolved(dwelling_id);
CREATE INDEX idx_dwelling_inventory_category_item ON dwelling_inventory_resolved(item_category, item_name);

-- Every triggered rule is recorded, not only the principal rule on an item.
-- A NULL inventory_id represents an assignment at dwelling level. The composite
-- FK prevents an assignment from linking to another dwelling's inventory row.
CREATE TABLE dwelling_rule_assignments (
    application_id INTEGER PRIMARY KEY,
    dwelling_id INTEGER NOT NULL REFERENCES dwelling_resolved(dwelling_id) ON DELETE CASCADE,
    inventory_id INTEGER,
    rule_id TEXT NOT NULL REFERENCES dwelling_resolution_rules(rule_id) ON UPDATE CASCADE,
    resolution_notes TEXT,
    FOREIGN KEY (inventory_id, dwelling_id)
        REFERENCES dwelling_inventory_resolved(inventory_id, dwelling_id) ON DELETE CASCADE
);
CREATE INDEX idx_dwelling_rule_assignments_dwelling ON dwelling_rule_assignments(dwelling_id);
CREATE INDEX idx_dwelling_rule_assignments_rule ON dwelling_rule_assignments(rule_id);
"""
SCHEMA_SQL += DWELLING_SCHEMA_SQL

# Statistical schema added in v7; also used for the v6 migration.
STATISTICAL_SCHEMA_SQL = r"""
-- Inferred partition count bounds. Both NULL until the dwelling resolver has
-- inferred them from the original geometry. The pair (3, 4) is one outcome.
ALTER TABLE dwelling_resolved ADD COLUMN partition_count_min INTEGER
    CHECK (partition_count_min IN (0, 1, 2, 3, 5, 6));
ALTER TABLE dwelling_resolved ADD COLUMN partition_count_max INTEGER
    CHECK ((partition_count_min IS NULL AND partition_count_max IS NULL) OR
           (partition_count_min IS NOT NULL AND partition_count_max IS NOT NULL AND
            ((partition_count_min = 3 AND partition_count_max = 4) OR
             (partition_count_min <> 3 AND partition_count_max = partition_count_min))));

-- NULL settlement_code identifies the pooled survey population. Separate
-- unique indexes enforce the pooled keys (SQLite otherwise allows duplicate
-- NULLs in composite unique keys). Never insert a fictitious settlement.
CREATE TABLE item_quantity_pmf (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    item_category TEXT NOT NULL CHECK (item_category IN ('item_fixed', 'item_movable', 'item_fuel')),
    item_name TEXT NOT NULL REFERENCES item_dictionary(item_name) ON UPDATE CASCADE ON DELETE CASCADE,
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('item', 'm2', 'm', 'L', 'kg')),
    quantity_value REAL NOT NULL CHECK (quantity_value >= 0),
    item_frequency INTEGER NOT NULL CHECK (item_frequency > 0),
    item_probability REAL NOT NULL CHECK (item_probability BETWEEN 0 AND 1),
    n_observations INTEGER NOT NULL CHECK (n_observations >= item_frequency),
    UNIQUE (settlement_code, item_category, item_name, quantity_value)
);
CREATE UNIQUE INDEX idx_item_pmf_pooled ON item_quantity_pmf(item_category, item_name, quantity_value)
    WHERE settlement_code IS NULL;

CREATE TABLE item_quantity_summary (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    item_category TEXT NOT NULL CHECK (item_category IN ('item_fixed', 'item_movable', 'item_fuel')),
    item_name TEXT NOT NULL REFERENCES item_dictionary(item_name) ON UPDATE CASCADE ON DELETE CASCADE,
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('item', 'm2', 'm', 'L', 'kg')),
    n_observations INTEGER NOT NULL CHECK (n_observations >= 0),
    n_present INTEGER NOT NULL CHECK (n_present BETWEEN 0 AND n_observations),
    occurrence_probability REAL CHECK (occurrence_probability BETWEEN 0 AND 1),
    quantity_mean REAL CHECK (quantity_mean >= 0),
    quantity_mean_if_present REAL CHECK (quantity_mean_if_present > 0),
    quantity_mode REAL CHECK (quantity_mode >= 0),
    quantity_mode_if_present REAL CHECK (quantity_mode_if_present > 0),
    quantity_q25 REAL CHECK (quantity_q25 >= 0),
    quantity_median REAL CHECK (quantity_median >= 0),
    quantity_q75 REAL CHECK (quantity_q75 >= 0),
    quantity_max REAL CHECK (quantity_max >= 0),
    UNIQUE (settlement_code, item_category, item_name)
);
CREATE UNIQUE INDEX idx_item_summary_pooled ON item_quantity_summary(item_category, item_name)
    WHERE settlement_code IS NULL;

-- Exact observations use equal bounds. Partition range (3,4) is an atomic
-- outcome, not two observations or a fractional partition count.
CREATE TABLE dwelling_geometry_pmf (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    geometry_parameter TEXT NOT NULL CHECK (geometry_parameter IN ('area_floor_m2', 'wall_ext_area_m2', 'wall_int_area_m2', 'partition_count')),
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('m2', 'count')),
    value_min REAL NOT NULL CHECK (value_min >= 0),
    value_max REAL NOT NULL CHECK (value_max >= value_min),
    frequency INTEGER NOT NULL CHECK (frequency > 0),
    probability REAL NOT NULL CHECK (probability BETWEEN 0 AND 1),
    n_observations INTEGER NOT NULL CHECK (n_observations >= frequency),
    UNIQUE (settlement_code, geometry_parameter, value_min, value_max),
    CHECK ((geometry_parameter = 'partition_count' AND reference_unit = 'count' AND
            ((value_min = 3 AND value_max = 4) OR
             (value_min IN (0, 1, 2, 5, 6) AND value_min = value_max))) OR
           (geometry_parameter <> 'partition_count' AND reference_unit = 'm2' AND value_min = value_max))
);
CREATE UNIQUE INDEX idx_geometry_pmf_pooled ON dwelling_geometry_pmf(geometry_parameter, value_min, value_max)
    WHERE settlement_code IS NULL;

-- For geometry measured exactly, lower and upper summary bounds coincide.
-- For partitions, retain bounds rather than invent a split of the 3/4 group.
CREATE TABLE dwelling_geometry_summary (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    geometry_parameter TEXT NOT NULL CHECK (geometry_parameter IN ('area_floor_m2', 'wall_ext_area_m2', 'wall_int_area_m2', 'partition_count')),
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('m2', 'count')),
    n_observations INTEGER NOT NULL CHECK (n_observations >= 0),
    value_mean_min REAL CHECK (value_mean_min >= 0),
    value_mean_max REAL CHECK (value_mean_max >= value_mean_min),
    value_mode_min REAL CHECK (value_mode_min >= 0),
    value_mode_max REAL CHECK (value_mode_max >= value_mode_min),
    value_q25_min REAL CHECK (value_q25_min >= 0),
    value_q25_max REAL CHECK (value_q25_max >= value_q25_min),
    value_median_min REAL CHECK (value_median_min >= 0),
    value_median_max REAL CHECK (value_median_max >= value_median_min),
    value_q75_min REAL CHECK (value_q75_min >= 0),
    value_q75_max REAL CHECK (value_q75_max >= value_q75_min),
    value_max_min REAL CHECK (value_max_min >= 0),
    value_max_max REAL CHECK (value_max_max >= value_max_min),
    UNIQUE (settlement_code, geometry_parameter),
    CHECK ((geometry_parameter = 'partition_count' AND reference_unit = 'count') OR
           (geometry_parameter <> 'partition_count' AND reference_unit = 'm2'))
);
CREATE UNIQUE INDEX idx_geometry_summary_pooled ON dwelling_geometry_summary(geometry_parameter)
    WHERE settlement_code IS NULL;
"""
SCHEMA_SQL += STATISTICAL_SCHEMA_SQL

# PMF-derived representative output schema added in v8. These are grouped
# model estimates, never additional records for individual survey dwellings.
CALCULATED_OUTPUT_SCHEMA_SQL = r"""
-- This redundant index permits composite output FKs to enforce the item's
-- category and reference unit. It does not change the dictionary's rows/fields.
CREATE UNIQUE INDEX idx_item_dictionary_output_reference
    ON item_dictionary(item_name, type, reference_unit);

-- Detail means use the full quantity PMF including absence zeros. Conditional
-- fields use quantity > 0, and may legitimately be zero in carbon/energy units.
-- Optional quartile fields are NULL until calculated; result_status describes
-- the main expected values, not whether optional summaries were requested.
-- input_signature records the actual PMF/property inputs; timestamps alone do
-- not identify a model input state. All four result tables start empty.
CREATE TABLE dwelling_item_carbon_stock (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    item_category TEXT NOT NULL CHECK (item_category IN ('item_fixed', 'item_movable', 'item_fuel')),
    item_name TEXT NOT NULL,
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('item', 'm2', 'm', 'L', 'kg')),
    n_observations INTEGER NOT NULL CHECK (n_observations >= 0),
    n_present INTEGER NOT NULL CHECK (n_present BETWEEN 0 AND n_observations),
    occurrence_probability REAL CHECK (occurrence_probability BETWEEN 0 AND 1),
    expected_total_carbon_kgC REAL CHECK (expected_total_carbon_kgC >= 0),
    expected_fossil_carbon_kgC REAL CHECK (expected_fossil_carbon_kgC >= 0),
    expected_biog_carbon_kgC REAL CHECK (expected_biog_carbon_kgC >= 0),
    q25_total_carbon_kgC REAL CHECK (q25_total_carbon_kgC >= 0),
    median_total_carbon_kgC REAL CHECK (median_total_carbon_kgC >= 0),
    q75_total_carbon_kgC REAL CHECK (q75_total_carbon_kgC >= 0),
    q25_fossil_carbon_kgC REAL CHECK (q25_fossil_carbon_kgC >= 0),
    median_fossil_carbon_kgC REAL CHECK (median_fossil_carbon_kgC >= 0),
    q75_fossil_carbon_kgC REAL CHECK (q75_fossil_carbon_kgC >= 0),
    q25_biog_carbon_kgC REAL CHECK (q25_biog_carbon_kgC >= 0),
    median_biog_carbon_kgC REAL CHECK (median_biog_carbon_kgC >= 0),
    q75_biog_carbon_kgC REAL CHECK (q75_biog_carbon_kgC >= 0),
    mean_total_carbon_if_present_kgC REAL CHECK (mean_total_carbon_if_present_kgC >= 0),
    q25_total_carbon_if_present_kgC REAL CHECK (q25_total_carbon_if_present_kgC >= 0),
    median_total_carbon_if_present_kgC REAL CHECK (median_total_carbon_if_present_kgC >= 0),
    q75_total_carbon_if_present_kgC REAL CHECK (q75_total_carbon_if_present_kgC >= 0),
    mean_fossil_carbon_if_present_kgC REAL CHECK (mean_fossil_carbon_if_present_kgC >= 0),
    q25_fossil_carbon_if_present_kgC REAL CHECK (q25_fossil_carbon_if_present_kgC >= 0),
    median_fossil_carbon_if_present_kgC REAL CHECK (median_fossil_carbon_if_present_kgC >= 0),
    q75_fossil_carbon_if_present_kgC REAL CHECK (q75_fossil_carbon_if_present_kgC >= 0),
    mean_biog_carbon_if_present_kgC REAL CHECK (mean_biog_carbon_if_present_kgC >= 0),
    q25_biog_carbon_if_present_kgC REAL CHECK (q25_biog_carbon_if_present_kgC >= 0),
    median_biog_carbon_if_present_kgC REAL CHECK (median_biog_carbon_if_present_kgC >= 0),
    q75_biog_carbon_if_present_kgC REAL CHECK (q75_biog_carbon_if_present_kgC >= 0),
    result_status TEXT NOT NULL CHECK (result_status IN ('complete', 'incomplete', 'no_observations')),
    build_id TEXT NOT NULL CHECK (length(trim(build_id)) > 0),
    created_at_utc TEXT NOT NULL CHECK (length(trim(created_at_utc)) > 0),
    input_signature TEXT NOT NULL CHECK (length(trim(input_signature)) > 0),
    notes TEXT,
    UNIQUE (settlement_code, item_category, item_name),
    FOREIGN KEY (item_name, item_category, reference_unit)
        REFERENCES item_dictionary(item_name, type, reference_unit) ON UPDATE CASCADE ON DELETE CASCADE,
    CHECK ((n_observations = 0 AND occurrence_probability IS NULL) OR
           (n_observations > 0 AND occurrence_probability IS NOT NULL AND
            abs(occurrence_probability - 1.0 * n_present / n_observations) <= 1e-12)),
    CHECK (n_observations > 0 OR (expected_total_carbon_kgC IS NULL
            AND expected_fossil_carbon_kgC IS NULL
            AND expected_biog_carbon_kgC IS NULL
            AND q25_total_carbon_kgC IS NULL
            AND median_total_carbon_kgC IS NULL
            AND q75_total_carbon_kgC IS NULL
            AND q25_fossil_carbon_kgC IS NULL
            AND median_fossil_carbon_kgC IS NULL
            AND q75_fossil_carbon_kgC IS NULL
            AND q25_biog_carbon_kgC IS NULL
            AND median_biog_carbon_kgC IS NULL
            AND q75_biog_carbon_kgC IS NULL
            AND mean_total_carbon_if_present_kgC IS NULL
            AND q25_total_carbon_if_present_kgC IS NULL
            AND median_total_carbon_if_present_kgC IS NULL
            AND q75_total_carbon_if_present_kgC IS NULL
            AND mean_fossil_carbon_if_present_kgC IS NULL
            AND q25_fossil_carbon_if_present_kgC IS NULL
            AND median_fossil_carbon_if_present_kgC IS NULL
            AND q75_fossil_carbon_if_present_kgC IS NULL
            AND mean_biog_carbon_if_present_kgC IS NULL
            AND q25_biog_carbon_if_present_kgC IS NULL
            AND median_biog_carbon_if_present_kgC IS NULL
            AND q75_biog_carbon_if_present_kgC IS NULL)),
    CHECK (n_present > 0 OR (mean_total_carbon_if_present_kgC IS NULL
            AND q25_total_carbon_if_present_kgC IS NULL
            AND median_total_carbon_if_present_kgC IS NULL
            AND q75_total_carbon_if_present_kgC IS NULL
            AND mean_fossil_carbon_if_present_kgC IS NULL
            AND q25_fossil_carbon_if_present_kgC IS NULL
            AND median_fossil_carbon_if_present_kgC IS NULL
            AND q75_fossil_carbon_if_present_kgC IS NULL
            AND mean_biog_carbon_if_present_kgC IS NULL
            AND q25_biog_carbon_if_present_kgC IS NULL
            AND median_biog_carbon_if_present_kgC IS NULL
            AND q75_biog_carbon_if_present_kgC IS NULL)),
    CHECK ((result_status = 'complete'
            AND n_observations > 0
            AND expected_total_carbon_kgC IS NOT NULL
            AND expected_fossil_carbon_kgC IS NOT NULL
            AND expected_biog_carbon_kgC IS NOT NULL) OR
           (result_status = 'incomplete'
            AND n_observations > 0
            AND NOT (expected_total_carbon_kgC IS NOT NULL
            AND expected_fossil_carbon_kgC IS NOT NULL
            AND expected_biog_carbon_kgC IS NOT NULL)) OR
           (result_status = 'no_observations' AND n_observations = 0)),
    CHECK (q25_total_carbon_kgC <= median_total_carbon_kgC),
    CHECK (median_total_carbon_kgC <= q75_total_carbon_kgC),
    CHECK (q25_total_carbon_kgC <= q75_total_carbon_kgC),
    CHECK (q25_total_carbon_if_present_kgC <= median_total_carbon_if_present_kgC),
    CHECK (median_total_carbon_if_present_kgC <= q75_total_carbon_if_present_kgC),
    CHECK (q25_total_carbon_if_present_kgC <= q75_total_carbon_if_present_kgC),
    CHECK (q25_fossil_carbon_kgC <= median_fossil_carbon_kgC),
    CHECK (median_fossil_carbon_kgC <= q75_fossil_carbon_kgC),
    CHECK (q25_fossil_carbon_kgC <= q75_fossil_carbon_kgC),
    CHECK (q25_fossil_carbon_if_present_kgC <= median_fossil_carbon_if_present_kgC),
    CHECK (median_fossil_carbon_if_present_kgC <= q75_fossil_carbon_if_present_kgC),
    CHECK (q25_fossil_carbon_if_present_kgC <= q75_fossil_carbon_if_present_kgC),
    CHECK (q25_biog_carbon_kgC <= median_biog_carbon_kgC),
    CHECK (median_biog_carbon_kgC <= q75_biog_carbon_kgC),
    CHECK (q25_biog_carbon_kgC <= q75_biog_carbon_kgC),
    CHECK (q25_biog_carbon_if_present_kgC <= median_biog_carbon_if_present_kgC),
    CHECK (median_biog_carbon_if_present_kgC <= q75_biog_carbon_if_present_kgC),
    CHECK (q25_biog_carbon_if_present_kgC <= q75_biog_carbon_if_present_kgC),
    CHECK (expected_total_carbon_kgC IS NULL OR expected_fossil_carbon_kgC IS NULL OR expected_biog_carbon_kgC IS NULL OR
           abs(expected_total_carbon_kgC - expected_fossil_carbon_kgC - expected_biog_carbon_kgC)
               <= 1e-8 * max(1.0, expected_total_carbon_kgC))
);
CREATE UNIQUE INDEX idx_dwelling_item_carbon_stock_pooled ON dwelling_item_carbon_stock(item_category, item_name)
    WHERE settlement_code IS NULL;

-- Category totals and their whole-dwelling sum. Keep category sample sizes
-- separately: the whole row is a composite representative estimate, without
-- an invented overall observation count. Do not sum statistical quartiles.
-- n_items_resolved counts complete expected contributions, not complete mass.
CREATE TABLE dwelling_carbon_stock (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    inventory_scope TEXT NOT NULL CHECK (inventory_scope IN ('item_fixed', 'item_movable', 'item_fuel', 'whole_dwelling')),
    n_fixed INTEGER CHECK (n_fixed >= 0),
    n_movable INTEGER CHECK (n_movable >= 0),
    n_fuel INTEGER CHECK (n_fuel >= 0),
    n_items_expected INTEGER NOT NULL CHECK (n_items_expected >= 0),
    n_items_resolved INTEGER NOT NULL CHECK (n_items_resolved BETWEEN 0 AND n_items_expected),
    expected_total_carbon_kgC REAL CHECK (expected_total_carbon_kgC >= 0),
    expected_fossil_carbon_kgC REAL CHECK (expected_fossil_carbon_kgC >= 0),
    expected_biog_carbon_kgC REAL CHECK (expected_biog_carbon_kgC >= 0),
    result_status TEXT NOT NULL CHECK (result_status IN ('complete', 'incomplete', 'no_observations')),
    build_id TEXT NOT NULL CHECK (length(trim(build_id)) > 0),
    created_at_utc TEXT NOT NULL CHECK (length(trim(created_at_utc)) > 0),
    input_signature TEXT NOT NULL CHECK (length(trim(input_signature)) > 0),
    notes TEXT,
    UNIQUE (settlement_code, inventory_scope),
    CHECK ((inventory_scope = 'item_fixed' AND n_fixed IS NOT NULL AND n_movable IS NULL AND n_fuel IS NULL) OR
           (inventory_scope = 'item_movable' AND n_fixed IS NULL AND n_movable IS NOT NULL AND n_fuel IS NULL) OR
           (inventory_scope = 'item_fuel' AND n_fixed IS NULL AND n_movable IS NULL AND n_fuel IS NOT NULL) OR
           (inventory_scope = 'whole_dwelling' AND n_fixed IS NOT NULL AND n_movable IS NOT NULL AND n_fuel IS NOT NULL)),
    CHECK ((result_status = 'complete' AND n_items_resolved = n_items_expected AND
            (n_fixed IS NULL OR n_fixed > 0) AND (n_movable IS NULL OR n_movable > 0) AND (n_fuel IS NULL OR n_fuel > 0) AND
            expected_total_carbon_kgC IS NOT NULL AND expected_fossil_carbon_kgC IS NOT NULL AND expected_biog_carbon_kgC IS NOT NULL) OR
           (result_status = 'incomplete' AND coalesce(n_fixed, 0) + coalesce(n_movable, 0) + coalesce(n_fuel, 0) > 0 AND
            NOT (expected_total_carbon_kgC IS NOT NULL AND expected_fossil_carbon_kgC IS NOT NULL AND expected_biog_carbon_kgC IS NOT NULL)) OR
           (result_status = 'no_observations' AND coalesce(n_fixed, 0) + coalesce(n_movable, 0) + coalesce(n_fuel, 0) = 0 AND
            n_items_resolved = 0 AND expected_total_carbon_kgC IS NULL AND expected_fossil_carbon_kgC IS NULL AND expected_biog_carbon_kgC IS NULL)),
    CHECK (expected_total_carbon_kgC IS NULL OR expected_fossil_carbon_kgC IS NULL OR expected_biog_carbon_kgC IS NULL OR
           abs(expected_total_carbon_kgC - expected_fossil_carbon_kgC - expected_biog_carbon_kgC)
               <= 1e-8 * max(1.0, expected_total_carbon_kgC))
);
CREATE UNIQUE INDEX idx_dwelling_carbon_stock_pooled ON dwelling_carbon_stock(inventory_scope)
    WHERE settlement_code IS NULL;

CREATE TABLE dwelling_item_fuel_load (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    item_category TEXT NOT NULL CHECK (item_category IN ('item_fixed', 'item_movable', 'item_fuel')),
    item_name TEXT NOT NULL,
    reference_unit TEXT NOT NULL CHECK (reference_unit IN ('item', 'm2', 'm', 'L', 'kg')),
    n_observations INTEGER NOT NULL CHECK (n_observations >= 0),
    n_present INTEGER NOT NULL CHECK (n_present BETWEEN 0 AND n_observations),
    occurrence_probability REAL CHECK (occurrence_probability BETWEEN 0 AND 1),
    expected_fuel_load_MJ REAL CHECK (expected_fuel_load_MJ >= 0),
    q25_fuel_load_MJ REAL CHECK (q25_fuel_load_MJ >= 0),
    median_fuel_load_MJ REAL CHECK (median_fuel_load_MJ >= 0),
    q75_fuel_load_MJ REAL CHECK (q75_fuel_load_MJ >= 0),
    mean_fuel_load_if_present_MJ REAL CHECK (mean_fuel_load_if_present_MJ >= 0),
    q25_fuel_load_if_present_MJ REAL CHECK (q25_fuel_load_if_present_MJ >= 0),
    median_fuel_load_if_present_MJ REAL CHECK (median_fuel_load_if_present_MJ >= 0),
    q75_fuel_load_if_present_MJ REAL CHECK (q75_fuel_load_if_present_MJ >= 0),
    result_status TEXT NOT NULL CHECK (result_status IN ('complete', 'incomplete', 'no_observations')),
    build_id TEXT NOT NULL CHECK (length(trim(build_id)) > 0),
    created_at_utc TEXT NOT NULL CHECK (length(trim(created_at_utc)) > 0),
    input_signature TEXT NOT NULL CHECK (length(trim(input_signature)) > 0),
    notes TEXT,
    UNIQUE (settlement_code, item_category, item_name),
    FOREIGN KEY (item_name, item_category, reference_unit)
        REFERENCES item_dictionary(item_name, type, reference_unit) ON UPDATE CASCADE ON DELETE CASCADE,
    CHECK ((n_observations = 0 AND occurrence_probability IS NULL) OR
           (n_observations > 0 AND occurrence_probability IS NOT NULL AND
            abs(occurrence_probability - 1.0 * n_present / n_observations) <= 1e-12)),
    CHECK (n_observations > 0 OR (expected_fuel_load_MJ IS NULL
            AND q25_fuel_load_MJ IS NULL
            AND median_fuel_load_MJ IS NULL
            AND q75_fuel_load_MJ IS NULL
            AND mean_fuel_load_if_present_MJ IS NULL
            AND q25_fuel_load_if_present_MJ IS NULL
            AND median_fuel_load_if_present_MJ IS NULL
            AND q75_fuel_load_if_present_MJ IS NULL)),
    CHECK (n_present > 0 OR (mean_fuel_load_if_present_MJ IS NULL
            AND q25_fuel_load_if_present_MJ IS NULL
            AND median_fuel_load_if_present_MJ IS NULL
            AND q75_fuel_load_if_present_MJ IS NULL)),
    CHECK ((result_status = 'complete' AND n_observations > 0 AND expected_fuel_load_MJ IS NOT NULL) OR
           (result_status = 'incomplete' AND n_observations > 0 AND NOT (expected_fuel_load_MJ IS NOT NULL)) OR
           (result_status = 'no_observations' AND n_observations = 0)),
    CHECK (q25_fuel_load_MJ <= median_fuel_load_MJ),
    CHECK (median_fuel_load_MJ <= q75_fuel_load_MJ),
    CHECK (q25_fuel_load_MJ <= q75_fuel_load_MJ),
    CHECK (q25_fuel_load_if_present_MJ <= median_fuel_load_if_present_MJ),
    CHECK (median_fuel_load_if_present_MJ <= q75_fuel_load_if_present_MJ),
    CHECK (q25_fuel_load_if_present_MJ <= q75_fuel_load_if_present_MJ)
);
CREATE UNIQUE INDEX idx_dwelling_item_fuel_load_pooled ON dwelling_item_fuel_load(item_category, item_name)
    WHERE settlement_code IS NULL;

-- result_status describes energy completeness. A known load with missing area
-- remains a complete load and has NULL density. The area is the matching group's
-- positive-floor-area mean; the ratio is not a mean of dwelling-by-dwelling ratios.
CREATE TABLE dwelling_fuel_load (
    settlement_code TEXT REFERENCES settlements(settlement_code) ON UPDATE CASCADE,
    inventory_scope TEXT NOT NULL CHECK (inventory_scope IN ('item_fixed', 'item_movable', 'item_fuel', 'whole_dwelling')),
    n_fixed INTEGER CHECK (n_fixed >= 0),
    n_movable INTEGER CHECK (n_movable >= 0),
    n_fuel INTEGER CHECK (n_fuel >= 0),
    n_items_expected INTEGER NOT NULL CHECK (n_items_expected >= 0),
    n_items_resolved INTEGER NOT NULL CHECK (n_items_resolved BETWEEN 0 AND n_items_expected),
    expected_fuel_load_MJ REAL CHECK (expected_fuel_load_MJ >= 0),
    n_floor_area INTEGER NOT NULL CHECK (n_floor_area >= 0),
    representative_floor_area_m2 REAL CHECK (representative_floor_area_m2 > 0),
    fuel_load_density_MJ_m2 REAL CHECK (fuel_load_density_MJ_m2 >= 0),
    density_basis TEXT NOT NULL DEFAULT 'expected_load_over_mean_floor_area'
        CHECK (density_basis = 'expected_load_over_mean_floor_area'),
    result_status TEXT NOT NULL CHECK (result_status IN ('complete', 'incomplete', 'no_observations')),
    build_id TEXT NOT NULL CHECK (length(trim(build_id)) > 0),
    created_at_utc TEXT NOT NULL CHECK (length(trim(created_at_utc)) > 0),
    input_signature TEXT NOT NULL CHECK (length(trim(input_signature)) > 0),
    notes TEXT,
    UNIQUE (settlement_code, inventory_scope),
    CHECK ((inventory_scope = 'item_fixed' AND n_fixed IS NOT NULL AND n_movable IS NULL AND n_fuel IS NULL) OR
           (inventory_scope = 'item_movable' AND n_fixed IS NULL AND n_movable IS NOT NULL AND n_fuel IS NULL) OR
           (inventory_scope = 'item_fuel' AND n_fixed IS NULL AND n_movable IS NULL AND n_fuel IS NOT NULL) OR
           (inventory_scope = 'whole_dwelling' AND n_fixed IS NOT NULL AND n_movable IS NOT NULL AND n_fuel IS NOT NULL)),
    CHECK ((result_status = 'complete' AND n_items_resolved = n_items_expected AND
            (n_fixed IS NULL OR n_fixed > 0) AND (n_movable IS NULL OR n_movable > 0) AND (n_fuel IS NULL OR n_fuel > 0) AND
            expected_fuel_load_MJ IS NOT NULL) OR
           (result_status = 'incomplete' AND coalesce(n_fixed, 0) + coalesce(n_movable, 0) + coalesce(n_fuel, 0) > 0 AND
            NOT (expected_fuel_load_MJ IS NOT NULL)) OR
           (result_status = 'no_observations' AND coalesce(n_fixed, 0) + coalesce(n_movable, 0) + coalesce(n_fuel, 0) = 0 AND
            n_items_resolved = 0 AND expected_fuel_load_MJ IS NULL)),
    CHECK ((n_floor_area = 0 AND representative_floor_area_m2 IS NULL) OR
           (n_floor_area > 0 AND representative_floor_area_m2 IS NOT NULL)),
    CHECK (((expected_fuel_load_MJ IS NULL OR representative_floor_area_m2 IS NULL) AND fuel_load_density_MJ_m2 IS NULL) OR
           (expected_fuel_load_MJ IS NOT NULL AND representative_floor_area_m2 IS NOT NULL AND fuel_load_density_MJ_m2 IS NOT NULL AND
            abs(fuel_load_density_MJ_m2 - expected_fuel_load_MJ / representative_floor_area_m2)
                <= 1e-8 * max(1.0, expected_fuel_load_MJ / representative_floor_area_m2)))
);
CREATE UNIQUE INDEX idx_dwelling_fuel_load_pooled ON dwelling_fuel_load(inventory_scope)
    WHERE settlement_code IS NULL;
"""
SCHEMA_SQL += CALCULATED_OUTPUT_SCHEMA_SQL

# Reverse dependency order, used only to rebuild a verified empty v1 database.
V1_DROP_ORDER = (
    "warnings", "warning_definitions", "assumed_inventory",
    "geometry_parameters", "dwelling_observations", "settlements",
    "fixed_geometry", "item_components", "item_dictionary", "materials",
    "literature_sources", "ingest_log", "sources",
)
V2_TO_V5_TABLES = set(V1_DROP_ORDER) | {
    "item_resolution", "item_carbon_stock", "item_components_resolved",
}
V6_TABLES = (V2_TO_V5_TABLES - {"item_resolution"}) | {
    "item_resolution_rules", "dwelling_resolution_rules", "dwelling_geometry_rules",
    "dwelling_inventory_rules", "dwelling_fuel_rules", "energy_source_mapping",
    "dwelling_resolved", "dwelling_inventory_resolved", "dwelling_rule_assignments",
}

V7_TABLES = V6_TABLES | {
    "item_quantity_pmf", "item_quantity_summary",
    "dwelling_geometry_pmf", "dwelling_geometry_summary",
}
CALCULATED_OUTPUT_TABLES = {
    "dwelling_item_carbon_stock", "dwelling_carbon_stock",
    "dwelling_item_fuel_load", "dwelling_fuel_load",
}
EXPECTED_TABLES = V7_TABLES | CALCULATED_OUTPUT_TABLES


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


def migrate_to_v6(con: sqlite3.Connection, version: int) -> None:
    """Apply only outstanding migrations, inside the caller's transaction."""
    if sqlite3.sqlite_version_info < (3, 35, 0):
        raise RuntimeError("Schema migrations require SQLite 3.35 or newer.")
    if version == 2:
        con.execute("ALTER TABLE materials RENAME COLUMN source TO composition_source")
    if version <= 3:
        con.execute("ALTER TABLE item_components_resolved DROP COLUMN split_basis")
        con.execute("ALTER TABLE item_components_resolved DROP COLUMN split_fraction")
    if version <= 4:
        for field in ("wall_int_frame_item_name", "cooking_fuel_item_name",
                      "heating_fuel_item_name", "lighting_fuel_item_name", "other_fuel_item_name"):
            con.execute(f"ALTER TABLE dwelling_observations DROP COLUMN {field}")
        con.execute("ALTER TABLE dwelling_observations ADD COLUMN tyres_on_roof TEXT CHECK (tyres_on_roof IN ('yes', 'no'))")
    # SQLite updates referencing foreign keys on table rename.
    con.execute("ALTER TABLE item_resolution RENAME TO item_resolution_rules")
    con.execute("ALTER TABLE geometry_parameters RENAME COLUMN source TO citation")
    con.execute("ALTER TABLE geometry_parameters ADD COLUMN source_id TEXT REFERENCES sources(source_id)")
    con.execute("ALTER TABLE geometry_parameters ADD COLUMN source_row INTEGER CHECK (source_row >= 2)")
    con.execute("DROP INDEX idx_active_canonical_source")
    con.execute("""CREATE UNIQUE INDEX idx_active_canonical_source ON sources(data_source_type)
        WHERE is_active = 1 AND data_source_type IN ('vocab', 'survey', 'resolution', 'dwelling_resolution')""")
    execute_schema(con, DWELLING_SCHEMA_SQL)


def migrate_to_v7(con: sqlite3.Connection, version: int) -> None:
    """Preserve the v6 snapshot; new partition fields and PMFs start empty."""
    if version < 6:
        migrate_to_v6(con, version)
    execute_schema(con, STATISTICAL_SCHEMA_SQL)


def migrate_to_v8(con: sqlite3.Connection, version: int) -> None:
    """Keep v7 data/PMFs intact; create only empty calculated-output tables."""
    if version < 7:
        migrate_to_v7(con, version)
    execute_schema(con, CALCULATED_OUTPUT_SCHEMA_SQL)


def init_database(sqlite_path: str | Path) -> None:
    """Create v8 or migrate a recognised database; never erase populated data."""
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

                if ((version in (2, 3, 4, 5) and tables == V2_TO_V5_TABLES)
                        or (version == 6 and tables == V6_TABLES)
                        or (version == 7 and tables == V7_TABLES)):
                    migrate_to_v8(con, version)
                    actual_tables = {row[0] for row in con.execute("""
                        SELECT name FROM sqlite_master WHERE type='table'
                        AND name NOT LIKE 'sqlite_%'
                    """)}
                    if actual_tables != EXPECTED_TABLES:
                        raise RuntimeError("Migration did not produce the expected v8 table set.")
                    if con.execute("PRAGMA foreign_key_check").fetchone() is not None:
                        raise RuntimeError("Foreign key check failed during migration.")
                    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                    con.commit()
                    print(f"Migrated IS inventory database from v{version} to v{SCHEMA_VERSION}: {db_path}")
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
                raise RuntimeError("Embedded SCHEMA_SQL does not match the expected v8 table set.")
            if con.execute("PRAGMA foreign_key_check;").fetchone() is not None:
                raise RuntimeError("Foreign key check failed during initialisation.")
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
            con.commit()
            if upgrading:
                print(f"Upgraded blank IS inventory database from v1 to v8: {db_path}")
            else:
                print(f"Initialised blank IS inventory database: {db_path}")
            print(f"Created {len(EXPECTED_TABLES)} empty input, resolution, statistical and calculated-output tables (schema v{SCHEMA_VERSION}).")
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
