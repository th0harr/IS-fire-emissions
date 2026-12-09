-- IS inventory input schema, version 1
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
    WHERE is_active = 1 AND data_source_type IN ('vocab', 'survey');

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
    notes TEXT,
    source TEXT,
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
    density_kg_m3 REAL CHECK (density_kg_m3 > 0),
    mass_kg_per_reference_unit REAL CHECK (mass_kg_per_reference_unit >= 0),
    source TEXT,
    notes TEXT
);

-- Survey inputs: preserve all 48 workbook columns plus internal provenance.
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
    wall_int_frame_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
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
    cooking_fuel_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    cooking_fuel_quantity REAL CHECK (cooking_fuel_quantity >= 0),
    heating_energy_source TEXT,
    heating_fuel_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    heating_fuel_quantity REAL CHECK (heating_fuel_quantity >= 0),
    lighting_energy_source TEXT,
    lighting_fuel_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    lighting_fuel_quantity REAL CHECK (lighting_fuel_quantity >= 0),
    other_energy_source TEXT,
    other_fuel_item_name TEXT REFERENCES item_dictionary(item_name) ON UPDATE CASCADE,
    other_fuel_quantity REAL CHECK (other_fuel_quantity >= 0),
    warning_codes TEXT,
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
