# IS Inventory Database structure

Schema version 5 — operational inputs, item resolution rules and model-facing item properties. All tables are empty on initialisation.

```text
IS_inventory_db/
├─ raw/
│  └─ surveys/
│     └─ dwelling_survey.xlsx             # Standardised dwelling survey
│
├─ config/
│  └─ vocab/
│     ├─ IS_item_material_inputs.xlsx     # Active item, material and geometry workbook
│     └─ IS_inventory_resolution.xlsx     # Active separate item resolution rules workbook
│
└─ database/
   ├─ pooled_inventory.sqlite            # Main IS SQLite database
   │  ├─ sources                    # Source workbook metadata and version tracking
   │  │  ├─ source_id [PK]                             # Unique source identifier (SHA-256 file hash)
   │  │  ├─ data_source_type                           # Input type: vocab / survey / resolution
   │  │  ├─ source_description                         # Brief description of dataset
   │  │  ├─ source_org                                 # Organisation providing data, if applicable
   │  │  ├─ file_name                                  # Original workbook filename
   │  │  ├─ file_path                                  # Local workbook path
   │  │  ├─ url                                        # Source URL, if applicable
   │  │  ├─ date_collected                             # Original data collection date
   │  │  ├─ date_imported_utc                          # Timestamp of database import (UTC)
   │  │  ├─ notes                                      # Additional source metadata
   │  │  └─ is_active                                  # Active source version: 1 = active, 0 = inactive (default 1)
   │  │
   │  ├─ ingest_log                 # Ingestion records for auditing
   │  │  ├─ ingest_id [PK]                             # Unique ingestion log identifier (autoincrement)
   │  │  ├─ source_id [FK]                             # Link to sources.source_id; NULL if source removed
   │  │  ├─ data_source_type                           # Type of data ingested
   │  │  ├─ action                                     # Ingestion action performed
   │  │  ├─ status                                     # Status of recorded successful ingest
   │  │  ├─ message                                    # Log message or error summary
   │  │  ├─ started_utc                                # Ingestion start timestamp (UTC)
   │  │  ├─ finished_utc                               # Ingestion end timestamp (UTC)
   │  │  ├─ rows_inserted                              # Number of rows inserted
   │  │  └─ rows_deleted                               # Number of rows deleted
   │  │
   │  ├─ literature_sources         # Literature references from the sources worksheet
   │  │  ├─ citation_key [PK]                          # Unique literature citation identifier
   │  │  ├─ author                                     # Author(s) of the reference
   │  │  ├─ year                                       # Publication year
   │  │  ├─ title                                      # Title of the reference
   │  │  ├─ URL                                        # Reference URL
   │  │  └─ source_id [FK]                             # Link to the ingested vocabulary workbook in sources
   │  │
   │  ├─ materials                  # Material properties from the materials worksheet
   │  │  ├─ material_name [PK]                         # Internal material identifier
   │  │  ├─ material_description                       # User-facing material description
   │  │  ├─ density_kg_m3                              # Material density (kg/m³); must be positive if known
   │  │  ├─ kgC_kg                                     # Carbon mass per kg of material (kgC/kg), as supplied
   │  │  ├─ ratio_fossil                               # Fossil fraction of material carbon
   │  │  ├─ ratio_biog                                 # Biogenic fraction of material carbon
   │  │  ├─ density_basis                              # Basis of reported material density
   │  │  ├─ carbon_dry_kgC_kg                          # Carbon mass per kg of dry material (kgC/kg)
   │  │  ├─ dry_matter_fraction                        # Dry mass fraction of material
   │  │  ├─ calorific_value_MJ_kg                      # Material calorific value (MJ/kg); NULL if unknown
   │  │  ├─ calorific_value_basis                      # Optional basis (e.g. net, gross, unspecified)
   │  │  ├─ calorific_value_source                     # Optional literature citation text
   │  │  ├─ notes                                      # Material-level notes
   │  │  ├─ composition_source                         # Literature citation text supporting composition / material properties
   │  │  └─ source_id [FK]                             # Link to the ingested vocabulary workbook in sources
   │  │
   │  ├─ item_dictionary            # Item definitions from the items worksheet
   │  │  ├─ item_name [PK]                             # Internal item identifier
   │  │  ├─ item_description                           # User-facing item description
   │  │  ├─ type                                       # item_movable / item_fixed / item_fuel
   │  │  ├─ item_mass_kg                               # Specified reference mass (kg per reference_unit); NULL for derived/unknown mass
   │  │  ├─ reference_unit                             # Quantity unit: item / m2 / m / L / kg
   │  │  ├─ source                                     # Literature citation text from workbook
   │  │  ├─ notes                                      # Item-level notes
   │  │  ├─ status                                     # Status of the item definition, as supplied
   │  │  └─ source_id [FK]                             # Link to the ingested vocabulary workbook in sources
   │  │
   │  ├─ item_components            # Normalised constituent materials from the items worksheet
   │  │  ├─ item_name [PK, FK]                         # Link to item_dictionary.item_name; part of composite PK
   │  │  ├─ component_number [PK]                      # Component index (1 or greater); part of composite PK
   │  │  ├─ component_name                             # Component description
   │  │  ├─ material_name [FK]                         # Link to materials.material_name; NULL if unresolved
   │  │  └─ mass_contribution                          # Fraction of item reference mass attributable to component
   │  │
   │  ├─ fixed_geometry             # Independent geometry inputs for fixed items
   │  │  ├─ item_name [PK, FK]                         # Link to item_dictionary.item_name
   │  │  ├─ material_name [FK]                         # Link to materials.material_name
   │  │  ├─ geometry_method                            # Method used to derive reference mass
   │  │  ├─ thickness_m                                # Material or layer thickness (m)
   │  │  ├─ coverage_fraction                          # Fraction of reference area covered
   │  │  ├─ stud_width_m                               # Framing member width (m)
   │  │  ├─ stud_depth_m                               # Framing member depth (m)
   │  │  ├─ reference_unit                             # Unit for reference mass calculation
   │  │  ├─ source                                     # Literature citation text from workbook
   │  │  └─ notes                                      # Geometry calculation notes
   │  │
   │  ├─ settlements                # Settlement vocabulary derived from dwelling survey
   │  │  ├─ settlement_code [PK]                       # Unique internal settlement identifier
   │  │  └─ settlement_name                            # Settlement name as supplied
   │  │
   │  ├─ dwelling_observations      # Standardised dwelling survey (one row per case)
   │  │  ├─ dwelling_id [PK]                           # Internal dwelling observation identifier
   │  │  ├─ source_id [FK]                             # Link to the ingested survey workbook in sources
   │  │  ├─ source_row                                 # Original Excel row number (header is row 1)
   │  │  ├─ case_id [UNIQUE]                           # Unique survey case ID; final four digits retain padded form_id
   │  │  ├─ settlement_name [FK]                       # Settlement name; paired FK to settlements
   │  │  ├─ settlement_code [FK]                       # Settlement code; paired FK to settlements
   │  │  ├─ area_floor_m2                              # Dwelling floor area (m²)
   │  │  ├─ wall_ext_area_m2                           # External wall area (m²)
   │  │  ├─ wall_int_area_m2                           # Internal wall area (m²)
   │  │  ├─ wall_ext_cladding_item_name [FK]           # External wall cladding item
   │  │  ├─ wall_ext_frame_item_name [FK]              # External wall framing item
   │  │  ├─ wall_int_cladding_item_name [FK]           # Internal wall cladding item
   │  │  ├─ wall_int_wooden_frame                      # Surveyed internal wooden-frame response (yes/no; NULL if missing)
   │  │  ├─ floor_covering_item_name [FK]              # Floor covering item
   │  │  ├─ roof_covering_item_name [FK]               # Roof covering item
   │  │  ├─ roof_frame_item_name [FK]                  # Roof framing item
   │  │  ├─ tyres_roof_count                           # Recorded number of tyres on roof (NULL if blank)
   │  │  ├─ mattress_count                             # Number of mattresses
   │  │  ├─ mattress_item_name [FK]                    # Mattress item variant
   │  │  ├─ wardrobe_count                             # Number of wardrobes
   │  │  ├─ wardrobe_item_name [FK]                    # Wardrobe item variant
   │  │  ├─ cupboard_count                             # Number of cupboards
   │  │  ├─ cupboard_item_name [FK]                    # Cupboard item variant
   │  │  ├─ sofa_count                                 # Number of sofas
   │  │  ├─ sofa_item_name [FK]                        # Sofa item variant
   │  │  ├─ table_count                                # Number of tables
   │  │  ├─ table_item_name [FK]                       # Table item variant
   │  │  ├─ chair_count                                # Number of chairs
   │  │  ├─ chair_item_name [FK]                       # Chair item variant
   │  │  ├─ sideboard_count                            # Number of sideboards
   │  │  ├─ sideboard_item_name [FK]                   # Sideboard item variant
   │  │  ├─ cooker_count                               # Number of cookers
   │  │  ├─ cooker_item_name [FK]                      # Cooker item variant
   │  │  ├─ bed_frame_count                            # Number of bed frames
   │  │  ├─ bed_frame_item_name [FK]                   # Bed frame item variant
   │  │  ├─ fridge_freezer_count                       # Number of fridges / freezers
   │  │  ├─ tv_computer_count                          # Number of TVs / computers
   │  │  ├─ other_electrical_count                     # Number of other electrical items
   │  │  ├─ cooking_energy_source                      # Cooking energy source as supplied
   │  │  ├─ cooking_fuel_quantity                      # Cooking fuel quantity as supplied (units resolved later)
   │  │  ├─ heating_energy_source                      # Heating energy source as supplied
   │  │  ├─ heating_fuel_quantity                      # Heating fuel quantity as supplied (units resolved later)
   │  │  ├─ lighting_energy_source                     # Lighting energy source as supplied
   │  │  ├─ lighting_fuel_quantity                     # Lighting fuel quantity as supplied (units resolved later)
   │  │  ├─ other_energy_source                        # Other energy source as supplied
   │  │  ├─ other_fuel_quantity                        # Other fuel quantity as supplied (units resolved later)
   │  │  ├─ warning_codes                              # Record-level ingestion warning codes
   │  │  └─ tyres_on_roof                              # Surveyed tyre presence (yes/no; NULL if missing)
   │  │
   │  ├─ geometry_parameters        # General dwelling geometry assumptions (initially empty)
   │  │  ├─ parameter_name [PK]                        # Unique geometry parameter identifier
   │  │  ├─ value                                      # Numerical parameter value
   │  │  ├─ unit                                       # Parameter unit
   │  │  ├─ source                                     # Source or reference supporting parameter
   │  │  └─ notes                                      # Parameter assumptions and notes
   │  │
   │  ├─ assumed_inventory          # Additional assumed inventory (initially empty)
   │  │  ├─ assumed_item_id [PK]                       # Unique assumed inventory row identifier
   │  │  ├─ item_name [FK]                             # Link to item_dictionary.item_name
   │  │  ├─ count_assumed                              # Assumed item quantity
   │  │  ├─ dependency                                 # Dependency identifier, if applicable
   │  │  ├─ dependency_type                            # Type of dependency
   │  │  ├─ dependency_quantifier                      # Non-negative dependency multiplier
   │  │  └─ assumption_notes                           # Description of the assumption
   │  │
   │  ├─ warning_definitions        # Controlled warning vocabulary (initially empty)
   │  │  ├─ warning_code [PK]                          # Unique warning identifier
   │  │  ├─ warning_category                           # Warning category
   │  │  ├─ warning_severity                           # Warning severity
   │  │  └─ warning_description                        # Standard warning description
   │  │
   │  ├─ warnings                   # Record-specific ingestion and modelling warnings
   │  │  ├─ warning_id [PK]                            # Unique warning record identifier (autoincrement)
   │  │  ├─ ingest_id [FK]                             # Link to ingest_log.ingest_id, if applicable
   │  │  ├─ run_id                                     # Model run identifier; no FK
   │  │  ├─ stage                                      # Processing stage generating the warning
   │  │  ├─ dwelling_id [FK]                           # Link to dwelling_observations.dwelling_id, if applicable
   │  │  ├─ case_id                                    # Original case ID retained for historical reconciliation
   │  │  ├─ source_id [FK]                             # Link to sources.source_id, if applicable
   │  │  ├─ source_row                                 # Original workbook row number, if applicable
   │  │  ├─ item_name                                  # Associated item identifier, if applicable (not a FK)
   │  │  ├─ warning_category                           # Warning category
   │  │  ├─ warning_code [FK]                          # Link to warning_definitions.warning_code
   │  │  ├─ warning_severity                           # Severity of the generated warning
   │  │  ├─ warning_description                        # Record-specific warning description
   │  │  └─ resolution                                 # Assumption or correction applied, if any
   │  │
   │  ├─ item_resolution                # User-specified proxy contributions (one row per proxy)
   │  │  ├─ resolution_id [PK]                                # Internal resolution rule row identifier
   │  │  ├─ item_name [FK]                                    # Target item in item_dictionary; original definition retained
   │  │  ├─ proxy_type                                        # item / material
   │  │  ├─ proxy_name                                        # Referenced item_name or material_name; validated according to proxy_type
   │  │  ├─ split_basis                                       # mass / calorific / volume / item (last two reserved for future implementation)
   │  │  ├─ split_fraction                                    # Specified fraction of the selected split basis (0–1)
   │  │  ├─ source                                            # Optional literature citation text supporting the assumption
   │  │  ├─ notes                                             # Reason for the proxy and resolution assumption
   │  │  ├─ warning_code [FK]                                 # Optional link to warning_definitions.warning_code
   │  │  ├─ source_id [FK]                                    # Link to ingested resolution workbook in sources
   │  │  └─ source_row                                        # Original Excel row number
   │  │
   │  ├─ item_carbon_stock              # Model-facing item properties (one row per item)
   │  │  ├─ item_name [PK, FK]                                # Link to item_dictionary.item_name
   │  │  ├─ type                                              # Item category: item_movable / item_fixed / item_fuel
   │  │  ├─ reference_unit                                    # Quantity unit: item / m2 / m / L / kg
   │  │  ├─ density_kg_m3                                     # Resolved density (kg/m³), where meaningful; e.g. geometry material or fuel
   │  │  ├─ mass_kg_per_reference_unit                        # Resolved modelled mass (kg per reference unit)
   │  │  ├─ mass_is_complete                                  # 1 if the full physical mass is resolved; 0 if unknown or only partially represented
   │  │  ├─ mass_resolution_method                            # Method used: specified mass, geometry, density, etc.
   │  │  ├─ calorific_value_MJ_kg                             # Calculated calorific value (MJ/kg) of modelled composition
   │  │  ├─ fire_load_MJ_per_reference_unit                   # Resolved combustible energy (MJ per reference unit)
   │  │  ├─ carbon_total_kg                                   # Total combustible carbon (kgC per reference unit)
   │  │  ├─ carbon_fossil_kg                                  # Fossil carbon (kgC per reference unit)
   │  │  ├─ carbon_biog_kg                                    # Biogenic carbon (kgC per reference unit)
   │  │  ├─ resolution_status                                 # direct / assumed / unresolved
   │  │  ├─ resolution_method                                 # Composition resolution method, including proxy split basis
   │  │  ├─ resolution_notes                                  # Justification, limitations and assumptions applied
   │  │  ├─ warning_codes                                     # Associated warning codes
   │  │  ├─ source_id [FK]                                    # Vocabulary workbook provenance
   │  │  └─ resolution_source_id [FK]                         # Resolution workbook provenance, if rules were applied
   │  │
   │  └─ item_components_resolved       # Audit trail for direct components or proxy contributions
   │     ├─ item_name [PK, FK]                                # Link to item_carbon_stock.item_name; part of composite PK
   │     ├─ component_number [PK]                             # Resolved contribution number; part of composite PK
   │     ├─ input_component_number [FK]                       # Original component number, paired with item_name, if applicable
   │     ├─ resolution_id [FK]                                # Applied rule row, paired with item_name, if applicable
   │     ├─ component_name                                    # Description of the resolved contribution
   │     ├─ material_name [FK]                                # Material identifier; NULL for aggregated whole-item proxies
   │     ├─ mass_fraction                                     # Calculated mass fraction of the modelled reference mass
   │     ├─ density_kg_m3                                     # Material or meaningful proxy density (kg/m³)
   │     ├─ mass_kg_per_reference_unit                        # Contribution mass (kg per target reference unit)
   │     ├─ calorific_value_MJ_kg                             # Material or proxy calorific value (MJ/kg)
   │     ├─ fire_load_MJ_per_reference_unit                   # Contribution fire load (MJ per target reference unit)
   │     ├─ kgC_kg                                            # Material or proxy carbon fraction (kgC/kg)
   │     ├─ ratio_fossil                                      # Fossil fraction of contribution carbon
   │     ├─ ratio_biog                                        # Biogenic fraction of contribution carbon
   │     ├─ carbon_total_kg                                   # Contribution carbon (kgC per target reference unit)
   │     ├─ carbon_fossil_kg                                  # Contribution fossil carbon (kgC per target reference unit)
   │     ├─ carbon_biog_kg                                    # Contribution biogenic carbon (kgC per target reference unit)
   │     └─ notes                                             # Contribution-specific assumptions or unresolved properties
   │
   └─ pooled_inventory.lock              # Cooperative write lock, present when active
```

## Schema notes

- `[PK]` = primary key; `[FK]` = foreign key; `[UNIQUE]` = unique field. `item_components` has a composite primary key (`item_name`, `component_number`).
- `sources` records ingested workbook provenance; `literature_sources` records bibliographic references. The vocabulary `source` and `materials.composition_source` fields retain citation text rather than acting as foreign keys to `literature_sources`.
- One active canonical source is permitted per input type (`vocab`, `survey` or `resolution`). Previously ingested source records can remain inactive.
- `dwelling_observations` retains all 44 survey columns in a single staging table and adds four database fields (`dwelling_id`, `source_id`, `source_row`, `warning_codes`). Both `case_id` and the pair (`source_id`, `source_row`) are unique. `case_id` is stored as text to preserve its formatting.
- The pair (`settlement_code`, `settlement_name`) in `dwelling_observations` references the corresponding unique pair in `settlements`. All survey fields ending in `_item_name` reference `item_dictionary.item_name`.
- Schema v5 removes `wall_int_frame_item_name` and the four `*_fuel_item_name` fields (cooking, heating, lighting and other). The original wooden-frame response and energy-source classifications are retained; the corresponding model-facing item identifiers will be derived during dwelling resolution. `tyres_on_roof` and `tyres_roof_count` remain independent observations. The new column is appended in the database; survey ingestion will match by header name, not column position.
- Preserve `yes`/`no` as text and blanks as NULL in the staging table. Boolean conversion to integer 1/0 belongs in the future resolver. Zero-valued geometry may indicate genuine absence or missing information introduced during the original survey preparation; do not infer which during ingestion. Retain the supplied values and apply agreed resolution policies later.
- The expected survey population is 542 dwelling observations and nine settlements after ingestion. No survey resolution, category eligibility or dwelling carbon-stock tables are introduced in v5.
- Deleting an item definition cascades to its `item_components` and `fixed_geometry` rows; referenced survey observations and assumed inventory must be resolved before the item can be deleted. The relevant vocabulary and settlement foreign keys support cascading key updates.
- Unknown numerical or item/material values can be `NULL` where the schema permits. Zero remains distinct from `NULL`. The schema checks numerical ranges (including non-negative counts, masses and quantities, positive densities, and fractions between 0 and 1), but ingestion must validate integer counts, component mass-fraction totals and other cross-field consistency.
- `geometry_parameters`, `assumed_inventory` and `warning_definitions` are initially empty. The item resolver uses `warnings.run_id` to distinguish applied runs; there is currently no model-run table or foreign key for it. Historical warnings retain case and source-row provenance if a dwelling observation is removed.
- All 16 operational and item-resolution tables are empty after initialisation. No resolution rules or calculated values are seeded by initialisation. Dwelling-level geometry resolution, dwelling carbon stocks and statistical output tables remain future work.

## Item resolution (unchanged in schema v5)

### Input data and derived properties

- The existing `item_dictionary`, `item_components`, `materials` and `fixed_geometry` tables retain the independent input definitions. Unresolved components remain as supplied; the resolver must not replace them in these tables. The survey remains a separate wide staging table; schema v5 removes only its redundant derived mappings and restores tyre presence.
- `materials` is the single source of input density. `fixed_geometry` retains dimensions, coverage, material and method, but no density or calculated reference mass. `item_dictionary.item_mass_kg` remains available for independently specified masses; geometry- or density-derived masses should be blank in the revised input workbook.
- Material calorific values are optional non-negative values in MJ/kg. `calorific_value_basis` and `calorific_value_source` are optional metadata; absence or `unspecified` should not generate an error or warning. Missing numerical calorific values only affect computations that actually need them.
- There is no whole-item calorific override. Item calorific values are derived from material mass fractions and material calorific values. Carbon is calculated independently from `kgC_kg` and the fossil/biogenic ratios; calorific values affect carbon estimates only when required by a resolution rule.
- `item_resolution` stores external proxy rules, with workbook provenance and original row number. Each target can have multiple proxies, unique by (`item_name`, `proxy_type`, `proxy_name`). (`source_id`, `source_row`) is also unique. The rule's `proxy_name` is a polymorphic reference: ingestion must check its existence in `item_dictionary` or `materials` as appropriate. Optional warning codes must reference defined warning codes if supplied. Ingestion/resolution must validate a single common split basis, fractions summing to one (within numerical tolerance), and absence of circular dependencies. `mass` and `calorific` are the initial implementation scope; `volume` and `item` are reserved values, not yet supported calculations.

### Resolver calculations

1. Resolve mass per reference unit: use a specified mass when appropriate; for sheet geometry use density × thickness × coverage; for framing use density × stud width × stud depth; for liquid/volumetric fuel use density / 1000 for kg/L. Select the applicable method explicitly; do not treat a missing input mass as zero.
2. Calculate direct material contributions and aggregate the item carbon and calorific values. Where the calorific value is needed but a positive-mass component has unknown calorific value, retain NULL rather than silently summing the known components.
3. Apply proxy rules to unresolved items using a common mass basis. For mass splits, mass fraction = specified fraction. For calorific splits, mass fraction = (specified fraction / proxy calorific value) / sum(specified fraction / proxy calorific value). Positive calorific contributions require known, positive calorific values; zero-fraction proxies can be ignored. Whole-item proxy carbon stocks and fire loads are converted to per-kg properties before scaling to the target reference mass. Do not use a May whole-item calorific override. Future volume or item splits need their own implementation and validation.
4. Record model-facing item results in `item_carbon_stock` and contribution-level provenance in `item_components_resolved`. The latter has a composite PK (`item_name`, `component_number`); the optional input-component and rule references are composite FKs paired with `item_name`. A contribution cannot reference both an original component and a resolution rule. Only the final `mass_fraction` is stored in the resolved table. Original component fractions are available via `input_component_number` in `item_components`; original proxy split bases and fractions are available via `resolution_id` in `item_resolution`. Both references use `item_name` as part of the join. Model-facing tables expose one authoritative resolved value for each parameter; resolution methods, notes, completeness flags, source identifiers and warnings are retained. A whole-item proxy may be retained as one aggregated contribution rather than forcing a fictitious material definition.

### Missing properties and provenance

- A known non-combustible contribution can have zero carbon and zero fire load even when physical mass is unknown. Do not replace unknown combustible mass, carbon or energy with zero. `mass_is_complete` distinguishes a resolved full physical mass from a partial modelled mass (e.g. the wood-only contribution to mixed cladding). A modelled combustible stock may be complete even if full physical mass is not known.
- Item-level carbon and fire-load totals are NULL when the relevant complete estimate cannot be established; the individual known contributions remain available in `item_components_resolved`. Fossil and biogenic amounts may remain NULL even when total carbon is known. Do not use SQL SUM of incomplete contributions as though it were a complete stock. A calorific value in MJ/kg refers to the represented/modelled composition, not necessarily the full physical item mass.
- The model-facing density is only populated when an applicable density is meaningful; e.g. a material used for geometry or volumetric fuel. Do not use an arbitrary average density for composite items.
- The model-facing tables are derived and should be rebuilt after changes to vocabulary or resolution inputs. Ingestion must invalidate derived records in dependency order before replacing referenced input components or rules. Store workbook hashes and archive input workbook versions externally; source IDs do not archive the workbook contents. Historical model-run snapshots are not implemented by this schema.

## Initialisation and schema upgrades

The v5 initialiser creates a new blank database or automatically upgrades the recognised v1 table set when all 13 tables are empty. It rejects populated v1 databases and unrecognised schemas rather than deleting their contents. The v2-to-v3 change renames `materials.source` to `materials.composition_source`. The v3-to-v4 change removes `split_basis` and `split_fraction` from `item_components_resolved` only. The v4-to-v5 change removes the five redundant derived fields from `dwelling_observations` and adds nullable `tyres_on_roof` with a yes/no constraint. Existing rows and all remaining values, including item stocks, resolution rules, source records, logs and warning history, are preserved. Existing v2/v3 databases receive all outstanding changes in a single transaction. Column-removal migrations require SQLite 3.35 or newer. All upgrades are transactional. The normal command is unchanged:

```powershell
python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

Close any open SQLiteStudio transactions and retain a backup before upgrading. Expect schema version 5, 16 tables with zero rows for a blank database, integrity check `ok` and zero foreign key violations. An already initialised v5 database is left unchanged. A migrated database retains its existing row counts. Rebuild resolved item properties using `python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items --apply` if a fresh calculation is required. Vocabulary and item-rule reingestion is not required. If an older database already contains dwelling observations, the new tyre presence field is initially NULL; refresh the survey from the revised workbook once survey ingestion is implemented. An applied rebuild appends the current run's warnings to warning history.

The vocabulary and resolution workbooks are not created by the initialiser. Both have canonical filenames and are ingested from `config/vocab` under the database root. Versioned archive workbooks are ignored. See `ingest.md` for the implemented ingest routines. Item resolution is implemented; see `model.md` for the calculation methods and warning-history conventions. Dwelling survey ingestion remains to be implemented, followed by dwelling resolution rules and model-facing tables in a later schema revision.

The authoritative SQL definition is the `SCHEMA_SQL` string in `scripts/inventory/init_IS_inventory_db.py`. No separate SQL file is required. This document describes that schema and the implemented item resolver behaviour; see `model.md` for the modelling CLI and calculation methods.
