# IS Inventory Database structure

Schema version 7 — operational inputs, resolution rules, model-facing properties and empirical inventory/geometry statistics. All tables are empty on initialisation.

```text
IS_inventory_db/
├─ raw/
│  └─ surveys/
│     └─ dwelling_survey.xlsx             # Standardised dwelling survey
│
├─ config/
│  └─ vocab/
│     ├─ IS_item_material_inputs.xlsx     # Active item, material and geometry workbook
│     ├─ IS_inventory_resolution.xlsx     # Active item resolution rules workbook
│     └─ IS_dwelling_resolutions.xlsx     # Active dwelling rules, geometry parameters, fuel mappings and citations
│
└─ database/
   ├─ pooled_inventory.sqlite            # Main IS SQLite database
   │  ├─ sources                    # Source workbook metadata and version tracking
   │  │  ├─ source_id [PK]                             # Unique source identifier (SHA-256 file hash)
   │  │  ├─ data_source_type                           # Input type: vocab / survey / resolution / dwelling_resolution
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
   │  ├─ literature_sources         # Shared literature reference catalogue from input workbooks
   │  │  ├─ citation_key [PK]                          # Unique literature citation identifier
   │  │  ├─ author                                     # Author(s) of the reference
   │  │  ├─ year                                       # Publication year
   │  │  ├─ title                                      # Title of the reference
   │  │  ├─ URL                                        # Reference URL
   │  │  └─ source_id [FK]                             # Link to the workbook supplying the reference definition in sources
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
   │  │  ├─ citation                                   # Supporting literature citation key(s)
   │  │  ├─ notes                                      # Parameter assumptions and notes
   │  │  ├─ source_id [FK]                             # Dwelling rules workbook provenance (nullable for legacy rows)
   │  │  └─ source_row                                 # Original worksheet row (nullable for legacy rows)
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
   │  ├─ item_resolution_rules                # User-specified proxy contributions (one row per proxy)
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
   │  ├─ item_components_resolved       # Audit trail for direct components or proxy contributions
   │  │  ├─ item_name [PK, FK]                                # Link to item_carbon_stock.item_name; part of composite PK
   │  │  ├─ component_number [PK]                             # Resolved contribution number; part of composite PK
   │  │  ├─ input_component_number [FK]                       # Original component number, paired with item_name, if applicable
   │  │  ├─ resolution_id [FK]                                # Applied rule row, paired with item_name, if applicable
   │  │  ├─ component_name                                    # Description of the resolved contribution
   │  │  ├─ material_name [FK]                                # Material identifier; NULL for aggregated whole-item proxies
   │  │  ├─ mass_fraction                                     # Calculated mass fraction of the modelled reference mass
   │  │  ├─ density_kg_m3                                     # Material or meaningful proxy density (kg/m³)
   │  │  ├─ mass_kg_per_reference_unit                        # Contribution mass (kg per target reference unit)
   │  │  ├─ calorific_value_MJ_kg                             # Material or proxy calorific value (MJ/kg)
   │  │  ├─ fire_load_MJ_per_reference_unit                   # Contribution fire load (MJ per target reference unit)
   │  │  ├─ kgC_kg                                            # Material or proxy carbon fraction (kgC/kg)
   │  │  ├─ ratio_fossil                                      # Fossil fraction of contribution carbon
   │  │  ├─ ratio_biog                                        # Biogenic fraction of contribution carbon
   │  │  ├─ carbon_total_kg                                   # Contribution carbon (kgC per target reference unit)
   │  │  ├─ carbon_fossil_kg                                  # Contribution fossil carbon (kgC per target reference unit)
   │  │  ├─ carbon_biog_kg                                    # Contribution biogenic carbon (kgC per target reference unit)
   │  │  └─ notes                                             # Contribution-specific assumptions or unresolved properties
   │
   │  ├─ dwelling_resolution_rules         # Common dwelling resolution rule registry
   │  │  ├─ rule_id [PK]                                    # Unique rule identifier (e.g. G03, I05, F04a)
   │  │  ├─ rule_category                                   # geometry / inventory / fuel; identifies the source worksheet
   │  │  ├─ data_issue                                      # Human-readable description of the problematic observation; NULL for routine mapping F01
   │  │  ├─ resolution_method                               # Method selected by the rule; calculation logic remains in Python
   │  │  ├─ warning_code [FK]                               # Link to warning_definitions.warning_code; NULL if not required
   │  │  ├─ exclude_from_model_default                      # 1 if this rule triggers default output exclusion; otherwise 0
   │  │  ├─ exclusion_scope                                 # dwelling / item; required when default exclusion is enabled
   │  │  ├─ exclude_from_category_statistics                # 1 if the associated inventory category is excluded from predictive statistics
   │  │  ├─ item_category                                   # item_fixed / item_movable / item_fuel; category affected by the rule
   │  │  ├─ citation                                        # Supporting literature citation key(s), comma-separated
   │  │  ├─ notes                                           # Resolution assumptions and methodological notes
   │  │  ├─ source_id [FK]                                  # Dwelling resolution workbook in sources
   │  │  └─ source_row                                      # Original worksheet row, unique within source and rule_category
   │  
   │  ├─ dwelling_geometry_rules           # Geometry-specific rule details
   │  │  ├─ rule_id [PK, FK]                                # Link to dwelling_resolution_rules.rule_id (geometry)
   │  │  └─ survey_field                                    # Affected survey field; detection and calculations handled by Python
   │  
   │  ├─ dwelling_inventory_rules          # Construction and movable inventory rule details
   │  │  ├─ rule_id [PK, FK]                                # Link to dwelling_resolution_rules.rule_id (inventory)
   │  │  ├─ survey_field                                    # Affected survey field(s) or field group
   │  │  └─ proxy_item_name [FK]                            # Explicit proxy in item_dictionary, where specified; NULL for dynamic modal proxies or no proxy
   │  
   │  ├─ dwelling_fuel_rules               # Stored fuel rule details
   │  │  ├─ rule_id [PK, FK]                                # Link to dwelling_resolution_rules.rule_id (fuel)
   │  │  ├─ survey_field                                    # Affected energy source and/or quantity fields
   │  │  └─ parameter_or_mapping                            # Associated parameter/mapping label, if specified in workbook
   │  
   │  ├─ energy_source_mapping             # Observed energy source to fuel item mapping
   │  │  ├─ energy_source [PK]                              # Canonical observed energy source
   │  │  ├─ item_name [FK]                                  # Fuel item in item_dictionary; NULL for electricity or unidentified fuel
   │  │  ├─ mapping_status                                  # mapped / no_stored_fuel / unresolved
   │  │  ├─ warning_code [FK]                               # Optional warning definition
   │  │  ├─ notes                                           # Mapping assumptions
   │  │  ├─ citation                                        # Supporting literature citation key(s)
   │  │  ├─ source_id [FK]                                  # Dwelling resolution workbook in sources
   │  │  └─ source_row                                      # Original worksheet row
   │  
   │  ├─ dwelling_resolved                 # Current model-facing dwelling properties (one row per survey case)
   │  │  ├─ dwelling_id [PK, FK]                            # Link to dwelling_observations.dwelling_id
   │  │  ├─ case_id [UNIQUE]                                # Original external case identifier
   │  │  ├─ settlement_code [FK]                            # Link to settlements.settlement_code
   │  │  ├─ area_floor_m2                                   # Resolved floor area (m²)
   │  │  ├─ wall_ext_area_m2                                # Resolved external wall area (m²)
   │  │  ├─ wall_int_area_m2                                # Resolved internal wall area (m²), recorded two-face convention
   │  │  ├─ roof_area_m2                                    # Calculated roof area (m²)
   │  │  ├─ wall_int_wooden_frame                           # Resolved boolean: 1 / 0 / NULL
   │  │  ├─ tyres_on_roof                                   # Resolved boolean: 1 / 0 / NULL
   │  │  ├─ eligible_fixed                                  # 1 if suitable for fixed combustible statistics
   │  │  ├─ eligible_movable                                # 1 if suitable for movable item statistics
   │  │  ├─ eligible_fuel                                   # 1 if suitable for stored fuel statistics
   │  │  ├─ omit_from_model_default                         # 1 if excluded from default whole-dwelling model output
   │  │  ├─ omit_from_model                                 # 1 if excluded under current run options
   │  │  ├─ warning_codes                                   # Current dwelling-level warning codes
   │  │  ├─ resolution_source_id [FK]                       # Active dwelling resolution workbook in sources
   │  │  ├─ run_id                                          # Current resolution execution identifier
   │  │  ├─ partition_count_min                             # Lower inferred partition count; NULL if unknown
   │  │  └─ partition_count_max                             # Upper inferred count; 3–4 is an unresolved layout pair
   │  
   │  ├─ dwelling_inventory_resolved       # Normalised inventory quantities (one row per inventory contribution)
   │  │  ├─ inventory_id [PK]                               # Internal contribution identifier
   │  │  ├─ dwelling_id [FK]                                # Link to dwelling_resolved.dwelling_id
   │  │  ├─ item_name [FK]                                  # Canonical item in item_dictionary; NULL if unresolved
   │  │  ├─ item_category                                   # item_fixed / item_movable / item_fuel
   │  │  ├─ inventory_role                                  # Construction element, movable item category or stored fuel role
   │  │  ├─ quantity                                        # Single resolved quantity in reference_unit; NULL if unquantified
   │  │  ├─ reference_unit                                  # item / m2 / m / L / kg; NULL if unresolved
   │  │  ├─ energy_uses                                     # Associated energy uses for reconciled stored fuels
   │  │  ├─ resolution_method                               # Direct, calculated, proxy, reconciled or other actual method
   │  │  ├─ rule_id [FK]                                    # Principal applied rule in dwelling_resolution_rules; NULL for routine calculations
   │  │  ├─ resolution_notes                                # Contribution-specific assumptions and provenance
   │  │  ├─ warning_codes                                   # Associated warning codes
   │  │  ├─ omit_from_model_default                         # Default contribution exclusion tag
   │  │  └─ omit_from_model                                 # Effective contribution exclusion tag
   │  
   │  ├─ dwelling_rule_assignments         # All rules applied to resolved dwellings or inventory contributions
   │  │  ├─ application_id [PK]                             # Unique assignment identifier
   │  │  ├─ dwelling_id [FK]                                # Link to dwelling_resolved.dwelling_id
   │  │  ├─ inventory_id [FK]                               # Optional link to dwelling_inventory_resolved, paired with dwelling_id; NULL for dwelling-level rule
   │  │  ├─ rule_id [FK]                                    # Link to dwelling_resolution_rules.rule_id
   │  │  └─ resolution_notes                                # Actual rule application details
   │  
   │  ├─ item_quantity_pmf                   # Empirical item quantity distributions
   │  │  ├─ settlement_code [FK]                            # Settlement; NULL for pooled survey
   │  │  ├─ item_category                                   # item_fixed / item_movable / item_fuel
   │  │  ├─ item_name [FK]                                  # Canonical item identifier
   │  │  ├─ reference_unit                                  # Item reference unit
   │  │  ├─ quantity_value                                  # Observed quantity per eligible dwelling
   │  │  ├─ item_frequency                                  # Number of dwellings at this support value
   │  │  ├─ item_probability                                # Frequency divided by eligible sample size
   │  │  └─ n_observations                                  # Eligible sample size
   │  
   │  ├─ item_quantity_summary               # Item occurrence and quantity statistics
   │  │  ├─ settlement_code [FK]                            # Settlement; NULL for pooled survey
   │  │  ├─ item_category                                   # Inventory category
   │  │  ├─ item_name [FK]                                  # Canonical item identifier
   │  │  ├─ reference_unit                                  # Item reference unit
   │  │  ├─ n_observations                                  # Eligible sample size
   │  │  ├─ n_present                                       # Number with positive quantity
   │  │  ├─ occurrence_probability                          # n_present / n_observations
   │  │  ├─ quantity_mean                                   # Mean including zeros
   │  │  ├─ quantity_mean_if_present                        # Mean conditional on positive quantity
   │  │  ├─ quantity_mode                                   # Most frequent quantity including zeros
   │  │  ├─ quantity_mode_if_present                        # Most frequent positive quantity
   │  │  ├─ quantity_q25                                    # Empirical lower quartile
   │  │  ├─ quantity_median                                 # Empirical median
   │  │  ├─ quantity_q75                                    # Empirical upper quartile
   │  │  └─ quantity_max                                    # Maximum observed quantity
   │  
   │  ├─ dwelling_geometry_pmf               # Empirical area and partition distributions
   │  │  ├─ settlement_code [FK]                            # Settlement; NULL for pooled survey
   │  │  ├─ geometry_parameter                              # area_floor_m2 / wall_ext_area_m2 / wall_int_area_m2 / partition_count
   │  │  ├─ reference_unit                                  # m2 or count
   │  │  ├─ value_min                                       # Lower support bound; equals upper for exact values
   │  │  ├─ value_max                                       # Upper support bound; (3,4) is a single partition outcome
   │  │  ├─ frequency                                       # Number of observations at this support pair
   │  │  ├─ probability                                     # Frequency divided by eligible sample size
   │  │  └─ n_observations                                  # Parameter-specific valid sample size
   │  
   │  └─ dwelling_geometry_summary           # Area and partition statistics with uncertainty bounds
   │     ├─ settlement_code [FK]                            # Settlement; NULL for pooled survey
   │     ├─ geometry_parameter                              # Area or partition count
   │     ├─ reference_unit                                  # m2 or count
   │     ├─ n_observations                                  # Parameter-specific valid sample size
   │     ├─ value_mean_min                                  # Mean — lower bound
   │     ├─ value_mean_max                                  # Mean — upper bound
   │     ├─ value_mode_min                                  # Modal support category — lower bound
   │     ├─ value_mode_max                                  # Modal support category — upper bound
   │     ├─ value_q25_min                                   # Lower quartile — lower bound
   │     ├─ value_q25_max                                   # Lower quartile — upper bound
   │     ├─ value_median_min                                # Median — lower bound
   │     ├─ value_median_max                                # Median — upper bound
   │     ├─ value_q75_min                                   # Upper quartile — lower bound
   │     ├─ value_q75_max                                   # Upper quartile — upper bound
   │     ├─ value_max_min                                   # Maximum — lower bound
   │     └─ value_max_max                                   # Maximum — upper bound
   │
   └─ pooled_inventory.lock              # Cooperative write lock, present when active
```

## Schema notes

- `[PK]` = primary key; `[FK]` = foreign key; `[UNIQUE]` = unique field. `item_components` has a composite primary key (`item_name`, `component_number`).
- `sources` records ingested workbook provenance; `literature_sources` records bibliographic references. The vocabulary `source` and `materials.composition_source` fields retain citation text rather than acting as foreign keys to `literature_sources`.
- One active canonical source is permitted per input type (`vocab`, `survey`, `resolution` or `dwelling_resolution`). Previously ingested source records can remain inactive.
- `dwelling_observations` retains all 44 survey columns in a single staging table and adds four database fields (`dwelling_id`, `source_id`, `source_row`, `warning_codes`). Both `case_id` and the pair (`source_id`, `source_row`) are unique. `case_id` is stored as text to preserve its formatting.
- The pair (`settlement_code`, `settlement_name`) in `dwelling_observations` references the corresponding unique pair in `settlements`. All survey fields ending in `_item_name` reference `item_dictionary.item_name`.
- Schema v5 removes `wall_int_frame_item_name` and the four `*_fuel_item_name` fields (cooking, heating, lighting and other). The original wooden-frame response and energy-source classifications are retained; the corresponding model-facing item identifiers will be derived during dwelling resolution. `tyres_on_roof` and `tyres_roof_count` remain independent observations. The new column is appended in the database; survey ingestion will match by header name, not column position.
- Preserve `yes`/`no` as text and blanks as NULL in the staging table. Boolean conversion to integer 1/0 belongs in the future resolver. Zero-valued geometry may indicate genuine absence or missing information introduced during the original survey preparation; do not infer which during ingestion. Retain the supplied values and apply agreed resolution policies later.
- The expected survey population is 542 dwelling observations and nine settlements after ingestion. The v5 staging structure is unchanged in v6. New dwelling rule and model-facing tables are created empty.
- Deleting an item definition cascades to its `item_components` and `fixed_geometry` rows; referenced survey observations and assumed inventory must be resolved before the item can be deleted. The relevant vocabulary and settlement foreign keys support cascading key updates.
- Unknown numerical or item/material values can be `NULL` where the schema permits. Zero remains distinct from `NULL`. The schema checks numerical ranges (including non-negative counts, masses and quantities, positive densities, and fractions between 0 and 1), but ingestion must validate integer counts, component mass-fraction totals and other cross-field consistency.
- `geometry_parameters`, `assumed_inventory` and `warning_definitions` are initially empty. The item resolver uses `warnings.run_id` to distinguish applied runs; there is currently no model-run table or foreign key for it. Historical warnings retain case and source-row provenance if a dwelling observation is removed.
- All 28 input, resolution and statistical tables are empty after fresh initialisation. No resolution rules or calculated values are seeded. Dwelling carbon-stock output tables remain future work.

## Item resolution (table renamed in schema v6; calculations unchanged)

### Input data and derived properties

- The existing `item_dictionary`, `item_components`, `materials` and `fixed_geometry` tables retain the independent input definitions. Unresolved components remain as supplied; the resolver must not replace them in these tables. The survey remains a separate wide staging table; schema v5 removes only its redundant derived mappings and restores tyre presence.
- `materials` is the single source of input density. `fixed_geometry` retains dimensions, coverage, material and method, but no density or calculated reference mass. `item_dictionary.item_mass_kg` remains available for independently specified masses; geometry- or density-derived masses should be blank in the revised input workbook.
- Material calorific values are optional non-negative values in MJ/kg. `calorific_value_basis` and `calorific_value_source` are optional metadata; absence or `unspecified` should not generate an error or warning. Missing numerical calorific values only affect computations that actually need them.
- There is no whole-item calorific override. Item calorific values are derived from material mass fractions and material calorific values. Carbon is calculated independently from `kgC_kg` and the fossil/biogenic ratios; calorific values affect carbon estimates only when required by a resolution rule.
- `item_resolution_rules` stores external proxy rules, with workbook provenance and original row number. Each target can have multiple proxies, unique by (`item_name`, `proxy_type`, `proxy_name`). (`source_id`, `source_row`) is also unique. The rule's `proxy_name` is a polymorphic reference: ingestion must check its existence in `item_dictionary` or `materials` as appropriate. Optional warning codes must reference defined warning codes if supplied. Ingestion/resolution must validate a single common split basis, fractions summing to one (within numerical tolerance), and absence of circular dependencies. `mass` and `calorific` are the initial implementation scope; `volume` and `item` are reserved values, not yet supported calculations.

### Resolver calculations

1. Resolve mass per reference unit: use a specified mass when appropriate; for sheet geometry use density × thickness × coverage; for framing use density × stud width × stud depth; for liquid/volumetric fuel use density / 1000 for kg/L. Select the applicable method explicitly; do not treat a missing input mass as zero.
2. Calculate direct material contributions and aggregate the item carbon and calorific values. Where the calorific value is needed but a positive-mass component has unknown calorific value, retain NULL rather than silently summing the known components.
3. Apply proxy rules to unresolved items using a common mass basis. For mass splits, mass fraction = specified fraction. For calorific splits, mass fraction = (specified fraction / proxy calorific value) / sum(specified fraction / proxy calorific value). Positive calorific contributions require known, positive calorific values; zero-fraction proxies can be ignored. Whole-item proxy carbon stocks and fire loads are converted to per-kg properties before scaling to the target reference mass. Do not use a May whole-item calorific override. Future volume or item splits need their own implementation and validation.
4. Record model-facing item results in `item_carbon_stock` and contribution-level provenance in `item_components_resolved`. The latter has a composite PK (`item_name`, `component_number`); the optional input-component and rule references are composite FKs paired with `item_name`. A contribution cannot reference both an original component and a resolution rule. Only the final `mass_fraction` is stored in the resolved table. Original component fractions are available via `input_component_number` in `item_components`; original proxy split bases and fractions are available via `resolution_id` in `item_resolution_rules`. Both references use `item_name` as part of the join. Model-facing tables expose one authoritative resolved value for each parameter; resolution methods, notes, completeness flags, source identifiers and warnings are retained. A whole-item proxy may be retained as one aggregated contribution rather than forcing a fictitious material definition.

### Missing properties and provenance

- A known non-combustible contribution can have zero carbon and zero fire load even when physical mass is unknown. Do not replace unknown combustible mass, carbon or energy with zero. `mass_is_complete` distinguishes a resolved full physical mass from a partial modelled mass (e.g. the wood-only contribution to mixed cladding). A modelled combustible stock may be complete even if full physical mass is not known.
- Item-level carbon and fire-load totals are NULL when the relevant complete estimate cannot be established; the individual known contributions remain available in `item_components_resolved`. Fossil and biogenic amounts may remain NULL even when total carbon is known. Do not use SQL SUM of incomplete contributions as though it were a complete stock. A calorific value in MJ/kg refers to the represented/modelled composition, not necessarily the full physical item mass.
- The model-facing density is only populated when an applicable density is meaningful; e.g. a material used for geometry or volumetric fuel. Do not use an arbitrary average density for composite items.
- The model-facing tables are derived and should be rebuilt after changes to vocabulary or resolution inputs. Ingestion must invalidate derived records in dependency order before replacing referenced input components or rules. Store workbook hashes and archive input workbook versions externally; source IDs do not archive the workbook contents. Historical model-run snapshots are not implemented by this schema.

## Dwelling resolution (schema v6)

### Rule inputs and relationships

- The canonical `IS_dwelling_resolutions.xlsx` workbook retains its existing worksheet names: `geometry_resolution`, `inventory_resolution`, `fuel_resolution`, `energy_sources`, `geometry_parameters`, `warning_definitions` and `literature_sources`. The dwelling-rules ingester populates `dwelling_resolution_rules` and the three `dwelling_*_rules` detail tables, `energy_source_mapping`, and the existing parameter, warning and literature tables. `review_status` is a development aid and is not stored. `survey_field` is human-readable metadata; Python detects issues rather than interpreting it as executable logic.
- `dwelling_resolution_rules.rule_id` is the shared primary key. Each detail table uses the same key as its PK/FK. Ingestion ensures exactly one matching detail row per rule and agreement with `rule_category`. The geometry detail table stores `survey_field`; inventory adds `proxy_item_name`; fuel adds `parameter_or_mapping`. The workbook mapping label `energy_sources` remains valid metadata; the database table is `energy_source_mapping`.
- `geometry_parameters.source` is renamed to `citation`, with workbook provenance and row number added. Literature citations are comma-separated keys, not single-column FKs. The shared `literature_sources` catalogue retains references across vocabulary replacements; the rules ingester merges shared citation keys (including MAY2026) without deleting existing vocabulary references. `source_id` identifies the workbook that last supplied a citation definition, not every workbook using it.
- Existing `item_resolution` is renamed to `item_resolution_rules`; its `resolution_id` PK, the composite FK in `item_components_resolved`, and all item rule values are unchanged. The input worksheet `item_resolution`, Python module names, source type `resolution`, and warning stage `item_resolution` remain unchanged.

### Model-facing tables and inclusion

- `dwelling_resolved` retains one row per surveyed dwelling, with a single authoritative resolved value per geometry field, integer booleans (1 / 0 / NULL), independent eligibility flags for fixed, movable and fuel inventories, and default/effective whole-dwelling omission tags. Do not remove valid category contributions because another category is incomplete.
- `dwelling_inventory_resolved` records normalised inventory contributions with an item category, role, quantity, and reference unit. A role distinguishes the same item used in different construction elements; stored fuels are reconciled across energy uses. Unidentified items and unquantified contributions may remain NULL. Known zero contributions and unresolved quantities must remain distinguishable through warnings, method and category eligibility. No fabricated counts.
- `rule_id` in a contribution points to its principal rule, if any. `dwelling_rule_assignments` records every triggered rule, including additional diagnostic warnings and dwelling-level rules. The composite FK (`inventory_id`, `dwelling_id`) prevents assigning a rule to another dwelling's contribution. Assignment rows are the current resolved snapshot; historical warnings remain in `warnings`.
- Exclusion flags do not alter stored quantities. Whole-dwelling output filters on the effective omission flag; item-scoped exclusions also filter individual contribution records. Future predictive statistics use the independent category eligibility flags. The dwelling resolver supports --include_zero_areas, --include_zero_items and --include_all; these do not change category eligibility. Warning severity is independent of exclusion policy.
- The later carbon-stock model will multiply resolved quantities by item reference carbon stocks, retaining separate fixed, movable and fuel totals and fossil/biogenic contributions. PMFs must include zero quantities for absent items among eligible dwellings, not only positive occurrences. Schema v7 creates the item and geometry PMF and summary tables; dwelling carbon-stock tables remain future work.

### Dependencies and rebuilds

- Survey replacement cascades from `dwelling_observations` to `dwelling_resolved`, its inventory contributions and rule assignments. Historical warning rows are retained with their original case/source provenance.
- Vocabulary or item-rule replacement, and an applied item-property rebuild, invalidate the current resolved dwelling snapshot before replacing item results. Changing dwelling rules must invalidate only the dependent dwelling results before replacing the rule registry; child rule details cascade from that registry. The dwelling-rules ingester implements this transactionally.
- The existing `rules` CLI ingests both canonical rule workbooks independently. No dwelling rules, resolved dwellings or contributions are populated by schema migration. Rule ingestion populates the input tables only; model-facing tables remain empty until resolution.

## Inventory and geometry distributions (schema v7)

- Both item tables group by `settlement_code`, `item_category` and `item_name`. A NULL settlement code denotes the pooled survey population, not a missing settlement. Unique constraints on settlement-specific keys and partial unique indexes for pooled keys prevent duplicate distributions. PMF keys additionally include `quantity_value`; geometry PMF keys include `value_min` and `value_max`.
- Each item distribution uses the relevant independent eligibility flag in `dwelling_resolved`. Sum repeated contributions of the same item within a dwelling before calculating its PMF. Include zero quantities for genuinely absent items in eligible dwellings; do not treat an excluded or unresolved quantity as a known zero. Use variable support consisting of distinct observed quantities, with no fixed count range or arbitrary bins. Retain all vocabulary items, including those with zero occurrences. With no eligible observations, retain a summary with zero sample size and NULL statistics; no PMF rows. Frequencies and sample sizes are the basis for pooling settlements, not unweighted averages of probabilities.
- Unconditional statistics include zeros; conditional means and modes use positive quantities only. If an item never occurs, conditional statistics are NULL. For modal ties choose the smallest supported value; if every positive observation is unique and there is more than one, the conditional mode is NULL. Empirical quartiles use the inverse empirical CDF, not fixed-width interpolation. Item probabilities are fractions (0–1).
- Partition counts are inferred from the original geometry using May's original 2.4 m height and two-face area convention, independently of adjustable modelling parameters. The integer bounds (3, 4) represent one ambiguous layout category; do not split it or assume four. Unknown counts remain NULL. The v7 migration adds nullable columns but does not infer counts itself.
- Geometry distributions use parameter-specific valid observations, not the whole-dwelling exclusion or fixed-inventory eligibility flag. Zero floor/external area indicates unavailable geometry; include zero internal area/partition count only when absence is established. Exact areas have equal support bounds. Geometry summary means and quantiles report lower/upper bounds; mode reports the most frequent support pair (NULL if no informative mode). Exact measurements have identical summary bounds. No artificial partition-count mean is assumed.
- PMFs and summaries are derived snapshots, not input data. The numerical PMF builder and partition inference are not implemented by initialisation. Before populating them, extend upstream invalidation to clear all four tables on survey, rule, vocabulary or resolved inventory replacement; then rebuild them from the current dwelling snapshot. Do not use stale distributions.

## Initialisation and schema upgrades

The v7 initialiser creates a blank database or upgrades the recognised empty v1 schema. Populated v1 and unrecognised schemas are rejected. Recognised v2–v6 databases receive all outstanding migrations in one transaction:

- v2 → v3: rename `materials.source` to `composition_source`.
- v3 → v4: remove redundant `split_basis` and `split_fraction` from `item_components_resolved`.
- v4 → v5: remove the five redundant survey-derived mapping fields and add nullable `tyres_on_roof` (yes/no).
- v5 → v6: rename `item_resolution` to `item_resolution_rules`, rename `geometry_parameters.source` to `citation`, add geometry parameter provenance, extend the active-source index and create eight new dwelling rule/output tables.
- v6 → v7: add nullable partition-count bounds to `dwelling_resolved` and create four statistical output tables.

Existing rows and retained values, including item stocks, rule IDs, all survey records, ingestion logs and warning history, are preserved. Migration requires SQLite 3.35 or newer; close open SQLiteStudio transactions and retain a backup before upgrading. The existing CLI remains unchanged:

```powershell
python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

Expect schema version 7 and 28 tables. An already initialised v7 database is left unchanged. Migration from v6 preserves all existing records and retained numerical values; the four new tables are empty and the partition bounds are NULL. No reingestion or item-stock rebuild is necessary. Use the current v6-compatible item modules (which refer to `item_resolution_rules`). Rerun dwelling resolution once the partition inference update is installed, then run the forthcoming PMF builder.

The authoritative SQL is embedded in `scripts/inventory/init_IS_inventory_db.py`. No external SQL file is needed. Survey and dwelling-rule ingestion and dwelling resolution are implemented; partition inference, PMF population and dwelling carbon-stock calculations are subsequent implementation tasks.
