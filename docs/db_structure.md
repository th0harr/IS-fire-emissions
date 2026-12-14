# IS Inventory Database structure

Schema version 8 — operational inputs, resolution rules, model-facing properties, empirical inventory/geometry statistics and PMF-derived representative-dwelling carbon/fuel-load results. A fresh database starts empty. Upgrading an existing v7 database preserves its data and adds the four empty calculated-results tables.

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
   │  ├─ literature_sources         # Shared reference catalogue from input workbooks and code-defined emissions parameters
   │  │  ├─ citation_key [PK]                          # Unique literature citation identifier
   │  │  ├─ author                                     # Author(s) of the reference
   │  │  ├─ year                                       # Publication year
   │  │  ├─ title                                      # Title of the reference
   │  │  ├─ URL                                        # Reference URL; canonical DOI link where available
   │  │  └─ source_id [FK]                             # Link to the workbook or parameter module supplying the reference in sources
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
   │  │  ├─ calorific_value_MJ_kg                      # Material calorific / equivalent specific energy (MJ/kg); NULL if unknown
   │  │  ├─ calorific_value_basis                      # Optional energy basis (e.g. net, gross, effective experimental release)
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
   │  │  ├─ omit_from_model_default                         # Default exclusion tag, including propagated dwelling omission
   │  │  └─ omit_from_model                                 # Effective exclusion tag, including propagated dwelling omission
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
   │  ├─ dwelling_geometry_summary           # Area and partition statistics with uncertainty bounds
   │  │  ├─ settlement_code [FK]                            # Settlement; NULL for pooled survey
   │  │  ├─ geometry_parameter                              # Area or partition count
   │  │  ├─ reference_unit                                  # m2 or count
   │  │  ├─ n_observations                                  # Parameter-specific valid sample size
   │  │  ├─ value_mean_min                                  # Mean — lower bound
   │  │  ├─ value_mean_max                                  # Mean — upper bound
   │  │  ├─ value_mode_min                                  # Modal support category — lower bound
   │  │  ├─ value_mode_max                                  # Modal support category — upper bound
   │  │  ├─ value_q25_min                                   # Lower quartile — lower bound
   │  │  ├─ value_q25_max                                   # Lower quartile — upper bound
   │  │  ├─ value_median_min                                # Median — lower bound
   │  │  ├─ value_median_max                                # Median — upper bound
   │  │  ├─ value_q75_min                                   # Upper quartile — lower bound
   │  │  ├─ value_q75_max                                   # Upper quartile — upper bound
   │  │  ├─ value_max_min                                   # Maximum — lower bound
   │  │  └─ value_max_max                                   # Maximum — upper bound
   │  │
   │  ├─ dwelling_item_carbon_stock           # PMF-derived carbon contributions by representative dwelling/item
   │  │  ├─ settlement_code                                   # Settlement FK; NULL for pooled survey
   │  │  ├─ item_category                                     # item_fixed / item_movable / item_fuel; part of item composite FK
   │  │  ├─ item_name                                         # Canonical item; part of composite FK and grouped unique key
   │  │  ├─ reference_unit                                    # Input quantity unit; paired with item/category in composite FK
   │  │  ├─ n_observations                                    # Actual eligible item sample size, including valid absence zeros
   │  │  ├─ n_present                                         # Eligible observations with item quantity > 0
   │  │  ├─ occurrence_probability                            # n_present / n_observations; NULL for no observations
   │  │  ├─ expected_total_carbon_kgC                         # Expected total carbon (kgC), including absence zeros
   │  │  ├─ expected_fossil_carbon_kgC                        # Expected fossil carbon (kgC), including absence zeros
   │  │  ├─ expected_biog_carbon_kgC                          # Expected biogenic carbon (kgC), including absence zeros
   │  │  ├─ q25_total_carbon_kgC                              # Lower quartile of total carbon including absence zeros (kgC)
   │  │  ├─ median_total_carbon_kgC                           # Median of total carbon including absence zeros (kgC)
   │  │  ├─ q75_total_carbon_kgC                              # Upper quartile of total carbon including absence zeros (kgC)
   │  │  ├─ q25_fossil_carbon_kgC                             # Lower quartile of fossil carbon including absence zeros (kgC)
   │  │  ├─ median_fossil_carbon_kgC                          # Median of fossil carbon including absence zeros (kgC)
   │  │  ├─ q75_fossil_carbon_kgC                             # Upper quartile of fossil carbon including absence zeros (kgC)
   │  │  ├─ q25_biog_carbon_kgC                               # Lower quartile of biogenic carbon including absence zeros (kgC)
   │  │  ├─ median_biog_carbon_kgC                            # Median of biogenic carbon including absence zeros (kgC)
   │  │  ├─ q75_biog_carbon_kgC                               # Upper quartile of biogenic carbon including absence zeros (kgC)
   │  │  ├─ mean_total_carbon_if_present_kgC                  # Mean of total carbon among positive item quantities (kgC)
   │  │  ├─ q25_total_carbon_if_present_kgC                   # Lower quartile of total carbon among positive item quantities (kgC)
   │  │  ├─ median_total_carbon_if_present_kgC                # Median of total carbon among positive item quantities (kgC)
   │  │  ├─ q75_total_carbon_if_present_kgC                   # Upper quartile of total carbon among positive item quantities (kgC)
   │  │  ├─ mean_fossil_carbon_if_present_kgC                 # Mean of fossil carbon among positive item quantities (kgC)
   │  │  ├─ q25_fossil_carbon_if_present_kgC                  # Lower quartile of fossil carbon among positive item quantities (kgC)
   │  │  ├─ median_fossil_carbon_if_present_kgC               # Median of fossil carbon among positive item quantities (kgC)
   │  │  ├─ q75_fossil_carbon_if_present_kgC                  # Upper quartile of fossil carbon among positive item quantities (kgC)
   │  │  ├─ mean_biog_carbon_if_present_kgC                   # Mean of biogenic carbon among positive item quantities (kgC)
   │  │  ├─ q25_biog_carbon_if_present_kgC                    # Lower quartile of biogenic carbon among positive item quantities (kgC)
   │  │  ├─ median_biog_carbon_if_present_kgC                 # Median of biogenic carbon among positive item quantities (kgC)
   │  │  ├─ q75_biog_carbon_if_present_kgC                    # Upper quartile of biogenic carbon among positive item quantities (kgC)
   │  │  ├─ result_status                                     # complete / incomplete / no_observations; applies to main means
   │  │  ├─ build_id                                          # Nonblank identifier shared by one calculated output build
   │  │  ├─ created_at_utc                                    # Nonblank UTC calculation timestamp
   │  │  ├─ input_signature                                   # Nonblank deterministic fingerprint of the actual model inputs
   │  │  └─ notes                                             # Calculation, coverage or unresolved-value notes
   │  │
   │  ├─ dwelling_carbon_stock                # Expected category and whole-dwelling carbon stocks
   │  │  ├─ settlement_code                                   # Settlement FK; NULL for pooled survey
   │  │  ├─ inventory_scope                                   # item_fixed / item_movable / item_fuel / whole_dwelling
   │  │  ├─ n_fixed                                           # Fixed-category eligible count; NULL outside relevant scope
   │  │  ├─ n_movable                                         # Movable-category eligible count; NULL outside relevant scope
   │  │  ├─ n_fuel                                            # Stored-fuel-category eligible count; NULL outside relevant scope
   │  │  ├─ n_items_expected                                  # Number of item contributions expected in this scope
   │  │  ├─ n_items_resolved                                  # Number with complete expected metric contributions
   │  │  ├─ expected_total_carbon_kgC                         # Expected total carbon (kgC), including absence zeros
   │  │  ├─ expected_fossil_carbon_kgC                        # Expected fossil carbon (kgC), including absence zeros
   │  │  ├─ expected_biog_carbon_kgC                          # Expected biogenic carbon (kgC), including absence zeros
   │  │  ├─ result_status                                     # complete / incomplete / no_observations; applies to main means
   │  │  ├─ build_id                                          # Nonblank identifier shared by one calculated output build
   │  │  ├─ created_at_utc                                    # Nonblank UTC calculation timestamp
   │  │  ├─ input_signature                                   # Nonblank deterministic fingerprint of the actual model inputs
   │  │  └─ notes                                             # Calculation, coverage or unresolved-value notes
   │  │
   │  ├─ dwelling_item_fuel_load              # PMF-derived energy contributions by representative dwelling/item
   │  │  ├─ settlement_code                                   # Settlement FK; NULL for pooled survey
   │  │  ├─ item_category                                     # item_fixed / item_movable / item_fuel; part of item composite FK
   │  │  ├─ item_name                                         # Canonical item; part of composite FK and grouped unique key
   │  │  ├─ reference_unit                                    # Input quantity unit; paired with item/category in composite FK
   │  │  ├─ n_observations                                    # Actual eligible item sample size, including valid absence zeros
   │  │  ├─ n_present                                         # Eligible observations with item quantity > 0
   │  │  ├─ occurrence_probability                            # n_present / n_observations; NULL for no observations
   │  │  ├─ expected_fuel_load_MJ                             # Expected combustible energy (MJ), including absence zeros
   │  │  ├─ q25_fuel_load_MJ                                  # Lower quartile of fuel load including absence zeros (MJ)
   │  │  ├─ median_fuel_load_MJ                               # Median of fuel load including absence zeros (MJ)
   │  │  ├─ q75_fuel_load_MJ                                  # Upper quartile of fuel load including absence zeros (MJ)
   │  │  ├─ mean_fuel_load_if_present_MJ                      # Mean of fuel load among positive item quantities (MJ)
   │  │  ├─ q25_fuel_load_if_present_MJ                       # Lower quartile of fuel load among positive item quantities (MJ)
   │  │  ├─ median_fuel_load_if_present_MJ                    # Median of fuel load among positive item quantities (MJ)
   │  │  ├─ q75_fuel_load_if_present_MJ                       # Upper quartile of fuel load among positive item quantities (MJ)
   │  │  ├─ result_status                                     # complete / incomplete / no_observations; applies to main means
   │  │  ├─ build_id                                          # Nonblank identifier shared by one calculated output build
   │  │  ├─ created_at_utc                                    # Nonblank UTC calculation timestamp
   │  │  ├─ input_signature                                   # Nonblank deterministic fingerprint of the actual model inputs
   │  │  └─ notes                                             # Calculation, coverage or unresolved-value notes
   │  │
   │  └─ dwelling_fuel_load                   # Expected category/whole-dwelling energy and representative density
   │     ├─ settlement_code                                   # Settlement FK; NULL for pooled survey
   │     ├─ inventory_scope                                   # item_fixed / item_movable / item_fuel / whole_dwelling
   │     ├─ n_fixed                                           # Fixed-category eligible count; NULL outside relevant scope
   │     ├─ n_movable                                         # Movable-category eligible count; NULL outside relevant scope
   │     ├─ n_fuel                                            # Stored-fuel-category eligible count; NULL outside relevant scope
   │     ├─ n_items_expected                                  # Number of item contributions expected in this scope
   │     ├─ n_items_resolved                                  # Number with complete expected metric contributions
   │     ├─ expected_fuel_load_MJ                             # Expected combustible energy (MJ), including absence zeros
   │     ├─ n_floor_area                                      # Valid positive floor-area sample size for matching group
   │     ├─ representative_floor_area_m2                      # Mean positive floor area (m²); NULL when unavailable
   │     ├─ fuel_load_density_MJ_m2                           # Expected load / representative floor area (MJ/m²)
   │     ├─ density_basis                                     # expected_load_over_mean_floor_area
   │     ├─ result_status                                     # complete / incomplete / no_observations; applies to main means
   │     ├─ build_id                                          # Nonblank identifier shared by one calculated output build
   │     ├─ created_at_utc                                    # Nonblank UTC calculation timestamp
   │     ├─ input_signature                                   # Nonblank deterministic fingerprint of the actual model inputs
   │     └─ notes                                             # Calculation, coverage or unresolved-value notes
   │
   └─ pooled_inventory.lock              # Cooperative write lock, present when active
```

## Schema notes

- `[PK]` = primary key; `[FK]` = foreign key; `[UNIQUE]` = unique field. `item_components` has a composite primary key (`item_name`, `component_number`).
- `sources` records input provenance; `literature_sources` records bibliographic references. The vocabulary `source` and `materials.composition_source` fields retain citation text rather than acting as foreign keys to `literature_sources`.
- The emissions apply step registers the code-defined references `RID2025` and `HOL2023` in this existing catalogue. Their DOI links use `URL`; their supplying Python module has a dedicated `sources.data_source_type = emission_parameters` record. Applied catalogue changes are logged in `ingest_log`, with no schema change or invalidation of inventory results. Report parameter rows use comma-separated `citation_key` values; reporting remains read-only.
- One active canonical source is permitted per input type (`vocab`, `survey`, `resolution` or `dwelling_resolution`). Previously ingested source records can remain inactive.
- `dwelling_observations` retains all 44 survey columns in a single staging table and adds four database fields (`dwelling_id`, `source_id`, `source_row`, `warning_codes`). Both `case_id` and the pair (`source_id`, `source_row`) are unique. `case_id` is stored as text to preserve its formatting.
- The pair (`settlement_code`, `settlement_name`) in `dwelling_observations` references the corresponding unique pair in `settlements`. All survey fields ending in `_item_name` reference `item_dictionary.item_name`.
- Schema v5 removes `wall_int_frame_item_name` and the four `*_fuel_item_name` fields (cooking, heating, lighting and other). The original wooden-frame response and energy-source classifications are retained; the corresponding model-facing item identifiers will be derived during dwelling resolution. `tyres_on_roof` and `tyres_roof_count` remain independent observations. The new column is appended in the database; survey ingestion will match by header name, not column position.
- Preserve `yes`/`no` as text and blanks as NULL in the staging table. The dwelling resolver converts boolean values to integer 1/0/NULL. Zero-valued geometry may indicate genuine absence or missing information introduced during the original survey preparation; do not infer which during ingestion. Retain the supplied values and apply agreed resolution policies later.
- The supplied survey population is 542 dwelling observations and nine settlements after ingestion. The v5 staging structure is retained in v8. New rule and model-facing tables are created empty; ingestion and modelling populate them separately.
- Deleting an item definition cascades to its `item_components` and `fixed_geometry` rows; referenced survey observations and assumed inventory must be resolved before the item can be deleted. The relevant vocabulary and settlement foreign keys support cascading key updates.
- Unknown numerical or item/material values can be `NULL` where the schema permits. Zero remains distinct from `NULL`. The schema checks numerical ranges (including non-negative counts, masses and quantities, positive densities, and fractions between 0 and 1), but ingestion must validate integer counts, component mass-fraction totals and other cross-field consistency.
- `geometry_parameters`, `assumed_inventory` and `warning_definitions` are initially empty. The item resolver uses `warnings.run_id` to distinguish applied runs; there is currently no model-run table or foreign key for it. Historical warnings retain case and source-row provenance if a dwelling observation is removed.
- All 32 input, resolution, statistical and calculated-results tables are empty after fresh initialisation. No resolution rules or calculated values are seeded. A v7 upgrade preserves the existing 28 tables and their records and adds four empty PMF-derived carbon/fuel-load tables. The separate intermediate-output builders populate those four tables after PMF generation.

## Item resolution (table renamed in schema v6; calculations unchanged)

### Input data and derived properties

- The existing `item_dictionary`, `item_components`, `materials` and `fixed_geometry` tables retain the independent input definitions. Unresolved components remain as supplied; the resolver must not replace them in these tables. The survey remains a separate wide staging table; schema v5 removes only its redundant derived mappings and restores tyre presence.
- `materials` is the single source of input density. `fixed_geometry` retains dimensions, coverage, material and method, but no density or calculated reference mass. `item_dictionary.item_mass_kg` remains available for independently specified masses; geometry- or density-derived masses should be blank in the revised input workbook.
- Material calorific values are optional non-negative values in MJ/kg. The field can also hold an equivalent mass-specific energy derived from an area-specific experimental release, provided the conversion and interpretation are recorded in `calorific_value_basis`, `calorific_value_source` and `notes`. An area-specific value in MJ/m² must first be divided by the compatible material mass per area in kg/m²; it must not be entered directly as MJ/kg. These metadata remain optional; absence or `unspecified` should not generate an error or warning. Missing numerical calorific values only affect computations that actually need them.
- There is no whole-item calorific override. Item calorific values are derived from material mass fractions and material calorific values. Carbon is calculated independently from `kgC_kg` and the fossil/biogenic ratios; calorific values affect carbon estimates only when required by a resolution rule.
- `item_resolution_rules` stores external proxy rules, with workbook provenance and original row number. Each target can have multiple proxies, unique by (`item_name`, `proxy_type`, `proxy_name`). (`source_id`, `source_row`) is also unique. The rule's `proxy_name` is a polymorphic reference: ingestion must check its existence in `item_dictionary` or `materials` as appropriate. Optional warning codes must reference defined warning codes if supplied. Ingestion/resolution must validate a single common split basis, fractions summing to one (within numerical tolerance), and absence of circular dependencies. `mass` and `calorific` are the initial implementation scope; `volume` and `item` are reserved values, not yet supported calculations.

### Approved material-input assumptions (13 December 2026)

These changes belong to `IS_item_material_inputs.xlsx` and used the existing schema-v7 fields without requiring a migration. Those fields remain unchanged in v8. The v8 schema addition concerns the separate calculated-results tables; initialisation does not seed these workbook values.

- **Sofa textile.** For `sofa_cushioned`, replace `cotton_polyester_textile` with the existing `polyester_textile` in `textile_covers_wadding_and_felt`. Retain the component mass fraction 0.11033245021793008 (11.033245021793008%) and the 21 kg whole-item mass. Item notes record the provisional all-polyester assumption as a deviation from `AND2003`. Keep the original mixed-textile material definition. The resolved sofa adopts polyester's existing carbon fractions and calorific value, so total, fossil and biogenic carbon can change alongside fire load.
- **Hardboard energy.** Adopt 34.4 MJ/m² for ceiling-board linings from `MAY2026`, based on the numerically integrated experimental release attributed there to `WAN2020`. Retain the adopted 3.7 kg mass of a 1.22 m × 1.22 m sheet and its 3.2 mm thickness. The equivalent mass-specific value is `34.4 / (3.7 / (1.22 ** 2)) = 13.838097297297296 MJ/kg`; store this full-precision calculation in `materials.calorific_value_MJ_kg` for `hardboard`. Set its source to `MAY2026, WAN2020` and explain the conversion in the basis/notes. This is an effective experimental energy-release proxy, not an independently measured gross or net calorific value. At the adopted mass per area (2.4858908895458214 kg/m²), the existing ceiling-board calculation recovers 34.4 MJ/m². Revisit the conversion if that mass-per-area basis changes.

Re-ingesting the vocabulary invalidates resolved item and dwelling properties, all four item/geometry PMF and summary tables, and the four dependent v8 carbon/fuel-load tables. Re-run item resolution, dwelling resolution, statistical-output generation and then the intermediate-output builders in that order. These material edits do not change the observed item counts; the regenerated quantity PMFs retain their occurrence/count interpretation, separate from carbon and energy properties.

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

## Dwelling resolution (introduced in schema v6)

### Rule inputs and relationships

- The canonical `IS_dwelling_resolutions.xlsx` workbook retains its existing worksheet names: `geometry_resolution`, `inventory_resolution`, `fuel_resolution`, `energy_sources`, `geometry_parameters`, `warning_definitions` and `literature_sources`. The dwelling-rules ingester populates `dwelling_resolution_rules` and the three `dwelling_*_rules` detail tables, `energy_source_mapping`, and the existing parameter, warning and literature tables. `review_status` is a development aid and is not stored. `survey_field` is human-readable metadata; Python detects issues rather than interpreting it as executable logic.
- `dwelling_resolution_rules.rule_id` is the shared primary key. Each detail table uses the same key as its PK/FK. Ingestion ensures exactly one matching detail row per rule and agreement with `rule_category`. The geometry detail table stores `survey_field`; inventory adds `proxy_item_name`; fuel adds `parameter_or_mapping`. The workbook mapping label `energy_sources` remains valid metadata; the database table is `energy_source_mapping`.
- `geometry_parameters.source` is renamed to `citation`, with workbook provenance and row number added. Literature citations are comma-separated keys, not single-column FKs. The shared `literature_sources` catalogue retains references across vocabulary replacements; the rules ingester merges shared citation keys (including MAY2026) without deleting existing vocabulary references. `source_id` identifies the workbook that last supplied a citation definition, not every workbook using it.
- Existing `item_resolution` is renamed to `item_resolution_rules`; its `resolution_id` PK, the composite FK in `item_components_resolved`, and all item rule values are unchanged. The input worksheet `item_resolution`, Python module names, source type `resolution`, and warning stage `item_resolution` remain unchanged.

### Model-facing tables and inclusion

- `dwelling_resolved` retains one row per surveyed dwelling, with a single authoritative resolved value per geometry field, integer booleans (1 / 0 / NULL), independent eligibility flags for fixed, movable and fuel inventories, and default/effective whole-dwelling omission tags. Do not remove valid category contributions because another category is incomplete.
- `dwelling_inventory_resolved` records normalised inventory contributions with an item category, role, quantity, and reference unit. A role distinguishes the same item used in different construction elements; stored fuels are reconciled across energy uses. Unidentified items and unquantified contributions may remain NULL. Known zero contributions and unresolved quantities must remain distinguishable through warnings, method and category eligibility. No fabricated counts.
- `rule_id` in a contribution points to its principal rule, if any. `dwelling_rule_assignments` records every triggered rule, including additional diagnostic warnings and dwelling-level rules. The composite FK (`inventory_id`, `dwelling_id`) prevents assigning a rule to another dwelling's contribution. Assignment rows are the current resolved snapshot; historical warnings remain in `warnings`.
- Exclusion flags do not alter stored quantities. The effective omission flag records the current row-level inclusion policy; the v8 representative-dwelling outputs use the established PMF populations without imposing an additional complete-case filter. Item PMFs use independent category eligibility and distinguish inherited dwelling omissions from explicit contribution exclusions through all rule assignments. An excluded contribution or NULL quantity for a known item removes that entire dwelling/item observation from its denominator; the remaining roles are not treated as a complete total. The dwelling resolver supports `--include_zero_areas`, `--include_zero_items` and `--include_all`; these do not change category eligibility. Warning severity is independent of exclusion policy.
- The carbon-stock and fuel-load builders multiply the unconditional PMF mean quantities by the resolved item reference carbon/energy properties, retaining separate fixed, movable and stored-fuel estimates. They use `quantity_mean` for the primary expected values. Valid absence zeros remain in the PMFs and expected outputs; conditional summaries occupy separately named fields. The v8 tables store representative estimates by settlement, category and item; they do not store a new set of calculations for each survey-response dwelling.

### Dependencies and rebuilds

- Survey replacement explicitly invalidates the four statistical outputs, their four dependent v8 carbon/fuel-load outputs and the resolved dwelling snapshot before replacing raw observations or removing obsolete settlements. Inventory contributions and rule assignments cascade from the deleted resolved dwellings. Historical warning rows retain their original case/source provenance.
- Vocabulary or item-rule replacement, and an applied item-property rebuild, invalidate the statistical outputs and current resolved dwelling snapshot before replacing item results. Changing dwelling rules clears the statistical and dependent dwelling outputs before replacing the rule registry; child rule details cascade from that registry. Applied dwelling resolution also clears the statistical tables. These actions use the shared statistical invalidation helper in the caller's transaction, so failures restore the previous outputs.
- Statistical and v8 representative-output rows have no dwelling foreign key. They require explicit invalidation, including pooled rows with NULL settlement codes. The updated `statistical_outputs.py` helper clears the four dependent calculated-results tables before clearing the four PMF/summary tables. Unchanged active inputs skipped by ingestion do not clear results; preview does not modify the live database.
- The existing `rules` CLI ingests both canonical rule workbooks independently. No dwelling rules, resolved dwellings or contributions are populated by schema migration. Rule ingestion populates the input tables only; model-facing tables remain empty until resolution.

## Inventory and geometry distributions (introduced in schema v7)

Implemented by `scripts/inventory/build_inventory_distributions.py`, registered
as `scripts.model --type inventory`. Their v7 table definitions and statistical
conventions are retained in v8.

- Both item tables group by `settlement_code`, `item_category` and `item_name`.
  The dictionary uses the existing `type` field for the same category values;
  the builder aliases it to `item_category`. A NULL settlement code denotes
  the pooled survey population. Settlement-specific unique keys and partial
  unique indexes for pooled keys prevent duplicate distributions. PMF keys
  additionally include `quantity_value`; geometry PMF keys include
  `value_min` and `value_max`.
- Each item distribution starts with the relevant independent eligibility
  flag in `dwelling_resolved`. Sum repeated contributions of the same item
  within a dwelling before calculating its PMF. Include absence zeros among
  eligible observations, but do not treat excluded or unresolved quantities
  as known zeros. Explicit item-scope rule exclusions and unknown quantities
  for a known item remove the dwelling/item observation from its denominator.
  Item sample sizes can therefore differ within a category. A NULL item with
  positive or unknown quantity in an eligible category stops the build.
- Use distinct observed quantity totals as support, without a fixed count
  range, arbitrary bins or rounding. Retain all dictionary items, including
  those with zero occurrences. With a positive sample size and no occurrence,
  the distribution is concentrated at zero. With no eligible observations,
  retain a summary with `n_observations = 0`, `n_present = 0` and NULL
  statistics; do not create PMF rows. Settlement frequencies and sample sizes
  are combined for pooled distributions, rather than averaging probabilities.
- Unconditional statistics include zeros; conditional means and modes use
  positive quantities. If an item never occurs, conditional statistics are
  NULL. Modal ties choose the smallest support value; if several distinct
  positive values each occur once, `quantity_mode_if_present` is NULL. A single
  positive support value remains its own conditional mode. Empirical
  quartiles use the inverse empirical CDF (the first support value reaching
  `ceil(p * n_observations)` cumulative observations), with no interpolation.
  Item probabilities are fractions between zero and one.
- Partition inference is implemented by the dwelling resolver, using the
  original geometry and fixed source height of 2.4 m independently of
  adjustable modelling parameters. The integer bounds `(3, 4)` represent
  one ambiguous layout category; do not split it or substitute four or 3.5.
  Unsupported counts remain NULL. The v7 migration adds nullable columns but
  does not populate them itself.
- Geometry distributions use parameter-specific populations: positive floor
  areas; positive external-wall areas; positive internal-wall areas plus
  zeros with inferred partition bounds `(0, 0)`; and all non-NULL partition
  pairs. Neither whole-dwelling omission nor `eligible_fixed` is a geometry
  filter. Known zero partitions/internal area remain usable when unrelated
  geometry is missing, including `BL6-0425` with a G05 assignment.
- Exact areas have equal support bounds. Geometry means use frequency-weighted
  lower/upper endpoints. Quantiles select an ordered support category by
  inverse empirical CDF and retain its bounds. Mode is the most frequent
  support category, choosing the smallest on a tie, and maximum is the highest
  observed category. An empty population has a zero-size summary with NULL
  statistics and no PMF rows. Bounds for exact measurements coincide.
- PMFs and summaries are derived snapshots. Preview prepares them in a
  read-only transaction. Apply uses the cooperative lock and one
  `BEGIN IMMEDIATE` transaction to replace all four tables, including pooled
  rows. `statistical_outputs.py` first clears the dependent v8 calculated
  outputs, then clears these statistical tables through the survey,
  vocabulary, item-rule, dwelling-rule, item-resolution and dwelling-resolution
  paths. A failed replacement rolls back its invalidation.

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type inventory
python -m scripts.model --profile tom --db IS_inventory_db --type inventory --apply
```

`dwelling_inventory_resolved` remains the source for joint inventory, role and
fuel-use interrogation. Marginal PMFs do not retain co-occurrence. Q25–Q75
represents empirical variation rather than uncertainty in the mean; summing
item quartiles does not yield dwelling-total quartiles. Pooled results describe
the surveyed eligible samples, with different category denominators. See
`model.md` for the complete calculation and reporting conventions.

## PMF-derived representative-dwelling outputs (schema v8)

Schema v8 adds the storage for carbon-stock and fuel-load calculations. The
initializer creates the four tables empty. The intermediate-output builders
populate them from the existing PMFs and resolved item properties; initialisation
does not seed calculated values, build identifiers or source fingerprints.
The corresponding report and fire-database snapshot extensions remain later
stages.

### Implementation and commands

The existing `scripts/model.py` remains the thin command-line dispatcher.
`scripts/inventory/build_dwelling_outputs.py` registers output types and runs
selected builders within one database transaction. Shared input validation,
population metadata and statistical helpers are in
`scripts/inventory/dwelling_outputs.py`. The separate calculation modules are
`build_dwelling_carbon_stock.py` and `build_dwelling_fuel_load.py`.

From the project root, preview or populate both output families with:

```powershell
python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs
python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs --apply
```

To rebuild only one family, use `--type carbon_stock` or `--type fuel_load` with
the same preview/`--apply` convention. The unselected output family is preserved.
No additional schema migration, input re-ingest or PMF rebuild is required when
the existing v8 inputs and PMFs are already current. Installation and extension
details are in `intermediate_outputs.md`.

### Tables, row meaning and keys

| Table | Row meaning | Unique grouped key |
|---|---|---|
| `dwelling_item_carbon_stock` | One item's expected carbon contribution to a representative dwelling | `settlement_code`, `item_category`, `item_name` |
| `dwelling_carbon_stock` | Expected carbon for an inventory category or the whole representative dwelling | `settlement_code`, `inventory_scope` |
| `dwelling_item_fuel_load` | One item's expected energy contribution to a representative dwelling | `settlement_code`, `item_category`, `item_name` |
| `dwelling_fuel_load` | Expected energy for a category or whole representative dwelling, plus its modelled density | `settlement_code`, `inventory_scope` |

The new tables contain no `dwelling_id`. Their values are derived from the
existing quantity distributions and resolved item properties, rather than
reconstructing a carbon or energy result for each survey-response row.

`settlement_code` references a real settlement, or is NULL for the pooled
survey. Each table has a separate partial unique index for the pooled key;
the ordinary composite UNIQUE constraint alone cannot enforce uniqueness of
rows containing a NULL settlement. No artificial pooled settlement is inserted.

In the detail tables, the composite foreign key
`(item_name, item_category, reference_unit)` references
`item_dictionary(item_name, type, reference_unit)`. A new unique dictionary
index supports this constraint without changing its columns or data. Item keys
and reference units must match their definitions. A dictionary-item deletion
cascades to its detail rows; supported upstream operations also invalidate the
aggregate outputs explicitly.

`inventory_scope` is one of `item_fixed`, `item_movable`, `item_fuel` or
`whole_dwelling`. The first three retain the established inventory categories;
the fourth is an aggregate output scope, not a new item-dictionary category.
The whole-dwelling row sums the expected category contributions. Consumers must
select the required level rather than adding an aggregate to its components.

### Calculations and interpretation

For item `i` in settlement or pooled group `s`, the builders use:

```text
mean_quantity(i, s) = sum(quantity_value * item_probability)
                   = item_quantity_summary.quantity_mean

expected_carbon(i, s) = mean_quantity(i, s) * carbon_per_reference_unit(i)
expected_energy(i, s) = mean_quantity(i, s) * fire_load_MJ_per_reference_unit(i)
```

Carbon is calculated separately for total, fossil and biogenic stocks. The
existing `item_carbon_stock` values already describe one item reference unit,
so the energy factor must not be multiplied by item mass again. A detail
table's `reference_unit` describes the input quantity; its carbon and energy
outputs are contributions in kgC and MJ per representative dwelling.

Use the full PMF, including valid absence zeros. Do not substitute
`quantity_mean_if_present`, drop the probability mass at quantity zero, or multiply the
unconditional mean by occurrence probability again. Unknown or excluded survey
observations remain excluded according to the established PMF construction;
they do not become absence zeros. Pooled calculations use the pooled frequency
distributions, not an equally weighted average of settlement means.

Category and whole-dwelling expected values sum the relevant item expectations.
This uses linearity of expectation and does not require independence of items.
Different category populations produce a composite representative estimate;
there is no new all-category complete-case filter. Carbon stock and fuel load
use independent metric completeness: an item can have complete carbon but
unresolved energy. Full physical mass is not the criterion for either output.

The two aggregate tables contain expected values only. They have no whole-
dwelling median or quartile fields, because adding item quartiles does not
produce statistical quantiles of a dwelling total.

### Item statistics and valid zeros

Both detail tables retain the actual item-level `n_observations`, `n_present`
and `occurrence_probability`. The probability is NULL when there are no
observations; otherwise a CHECK requires it to equal
`n_present / n_observations` within numerical tolerance.

| Field group | Population and meaning |
|---|---|
| `expected_*` | Mean contribution across the full eligible item PMF, including valid zeros |
| `q25_*`, `median_*`, `q75_*` without `if_present` | Unconditional distribution summaries including valid zeros |
| `mean_*_if_present_*`, `q25_*_if_present_*`, `median_*_if_present_*`, `q75_*_if_present_*` | Conditional summaries where the original item quantity is greater than zero |

The carbon detail table supplies each statistic for total, fossil and biogenic
carbon. The fuel detail table supplies the corresponding energy statistic.
Quantiles retain the current inverse empirical-CDF convention, without
interpolation. The same non-negative fixed property factor scales each
item-level quantity statistic.

All numerical output fields permit a known zero. In particular, an item that
is present can have zero fossil carbon, zero biogenic carbon or zero energy;
its conditional statistics can therefore be zero. Conditional fields must be
NULL when `n_present = 0`. If `n_observations = 0`, every expected/statistical
field is NULL and `result_status` is `no_observations`. A positive-size sample
with no occurrence has a known zero unconditional expected contribution, even
when its item property is otherwise unresolved. Missing item-property records
are a source-coverage error; a present record with a NULL coefficient is an
unresolved property.

Available quartiles must be ordered Q25 <= median <= Q75. The current builders
calculate every unconditional and conditional item statistic supported by the
source data. Conditional quantity quartiles come from the positive-quantity PMF
before conversion to carbon or energy. A statistic remains NULL when its
population or required coefficient is unavailable. The schema also permits
optional statistics to be NULL; `result_status` describes the primary expected
values. The builders validate the stored quantity summaries against the PMFs
before calculating results.

### Aggregate populations and completeness

The aggregate tables store `n_fixed`, `n_movable` and `n_fuel` separately. A
category row requires only its relevant count and leaves the other two NULL;
a `whole_dwelling` row retains all three counts. Counts may differ and must not
be added to manufacture an overall observation count.

These fields describe the relevant category-eligible populations. Actual
item-specific denominators stay in the detail tables and may be smaller after
item-specific exclusions. The builders read grouped `eligible_fixed`,
`eligible_movable` and `eligible_fuel` counts from `dwelling_resolved` solely
for this metadata; doing so does not change the numerical PMF-derived
stock/load calculation or require calculating stocks per survey response.
Do not manufacture a common category count by summing or averaging item sample
sizes. If the required population metadata is unavailable, the builder must
report that missing prerequisite rather than inventing a denominator.

`n_items_expected` counts the item types/detail contributions required for the scope,
not the expected number of physical item occurrences;
`n_items_resolved` counts those with complete expected values for the requested
output. This concerns carbon/energy completeness, not physical-mass
completeness. Valid known-zero contributions can be resolved contributions.

| `result_status` | Meaning |
|---|---|
| `complete` | All required primary expected values are known. For aggregate rows, all expected item contributions are resolved and each relevant category has observations. Unequal category sample sizes are allowed. |
| `incomplete` | There are relevant observations but at least one primary expected value is unresolved. Carbon may retain individually known total/fossil/biogenic values while other parts remain NULL. |
| `no_observations` | The detail population, or all relevant aggregate category populations, is empty. Primary expected values are NULL; aggregate `n_items_resolved` is zero. |

Do not silently sum only known contributors and label the result complete.
Any aggregate carbon component affected by a missing required contribution must
remain NULL. Known component estimates can be retained where independently
complete. Expected total carbon must equal expected fossil plus biogenic carbon
within numerical tolerance whenever all three are supplied. The schema checks
the status/value combinations; the builders are responsible for calculating
and reconciling the contributions correctly.

### Fuel-load density

`dwelling_fuel_load` stores:

- `expected_fuel_load_MJ`: expected category or whole-dwelling energy.
- `n_floor_area`: number of valid positive floor-area observations in the
  matching settlement or pooled geometry distribution.
- `representative_floor_area_m2`: mean positive floor area from that geometry
  distribution/summary.
- `fuel_load_density_MJ_m2`: expected energy divided by representative area.
- `density_basis`: the fixed value `expected_load_over_mean_floor_area`.

All category rows for a group use that group's representative dwelling floor
area, so category densities describe contributions per square metre of floor
area. The denominator is not a lining, wall or roof area. The quantity is
modelled fuel-load density of the representative dwelling; it is not a mean
of individual survey-dwelling energy/area ratios.

An area sample of zero requires NULL representative area. A positive area
sample requires a positive representative area. When energy and area are both
known, density is required and a CHECK verifies their ratio within numerical
tolerance. If either is unknown, density must be NULL. A known zero energy
with positive area produces zero density. The fuel table's `result_status`
describes the energy estimate: a complete energy estimate can coexist with
unavailable area and NULL density.

### Build provenance, dependencies and later consumers

Every result row contains nonblank `build_id`, `created_at_utc` and
`input_signature` fields, plus optional `notes`. An output build assigns a new
identifier and UTC timestamp. All rows within one output family share a
deterministic SHA-256 signature of the relevant numerical input snapshot,
provenance such as source identifiers and notes, and the module's
`method_version`. Fuel-load signatures include the matching floor-area inputs;
numeric property values used only by another output family are excluded.
Rebuilding unchanged inputs refreshes the build identifier and timestamp while
retaining the input signature. A timestamp alone does not identify the input
data state. These fields describe the current output; they do not archive
earlier tables, input workbooks or model code. The existing `sources` catalogue
remains the workbook-provenance record.

The combined command reads one consistent input snapshot and assigns the same
build identifier and timestamp to both families. Preview opens a read-only
transaction and leaves the database unchanged. Apply uses the existing
cooperative lock and `BEGIN IMMEDIATE`; preparation, replacement and insertion
of the selected outputs form one transaction. A failure restores the previous
outputs. The current inventory report still exports item quantities; the
reporting additions will read the stored results, and a later IS inventory
snapshot can copy those same values and their provenance into the fire database.

The supplied `statistical_outputs.py` must be installed alongside the v8
initializer. It keeps `STATISTICAL_TABLES` as the existing four PMF/summary
tables and maintains the calculated tables separately. Clearing or rebuilding
statistical outputs first clears all four calculated-result tables in the
caller's transaction. This extends the existing dependency chain for survey,
vocabulary, item-rule, dwelling-rule, item-resolution and dwelling-resolution
updates. Preview and rolled-back operations do not leave the live database
with partially invalidated results.

The helper permits an untouched v7 database without the v8 output tables,
but it rejects an incomplete calculated-output table set or a v8 database
missing required output tables before deleting rows. Rebuilding a calculated
output alone clears only its intended output family, preserving other fresh
outputs derived from the same unchanged inputs.

## Initialisation and schema upgrades

The v8 initialiser creates a blank database or upgrades the recognised empty
v1 schema. Populated v1 and unrecognised schemas are rejected. Recognised
v2–v7 databases receive all outstanding migrations in one transaction:

- v2 → v3: rename `materials.source` to `composition_source`.
- v3 → v4: remove redundant `split_basis` and `split_fraction` from `item_components_resolved`.
- v4 → v5: remove the five redundant survey-derived mapping fields and add nullable `tyres_on_roof` (yes/no).
- v5 → v6: rename `item_resolution` to `item_resolution_rules`, rename `geometry_parameters.source` to `citation`, add geometry parameter provenance, extend the active-source index and create eight new dwelling rule/output tables.
- v6 → v7: add nullable partition-count bounds to `dwelling_resolved` and create four statistical output tables.
- v7 → v8: add four empty representative-dwelling carbon/fuel-load result tables, their grouped unique indexes and the composite-reference index on `item_dictionary`. Existing table columns and records are retained.

Existing rows and retained values, including item stocks, rule IDs, survey
records, PMFs, summaries, ingestion logs and warning history, are preserved.
The older pre-v6 migration path requires SQLite 3.35 or newer for its column
changes; the additive v7 → v8 path does not perform those column operations.
The existing CLI remains unchanged. From the Python project root:

```powershell
python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

Expect schema version **8** and **32** application tables. A recognised v8
database is left unchanged on another initialisation run, including any later
calculated results. For a v7 upgrade, the existing PMF/statistical tables retain
their rows and the four calculated-results tables start empty. No database
rebuild, input re-ingest, item-property rebuild or PMF rebuild is required solely
for this upgrade. In SQLiteStudio, refresh the database structure to see the
new tables.

Upgrades from v6 or earlier also run the historical v7 migration, so their new
partition bounds and PMF tables begin unpopulated. For those older versions,
run the current dwelling resolver to populate the bounds and then run
`inventory --apply`. This additional preparation is not required for a current
v7 database whose partition bounds and PMFs are already populated.

The authoritative SQL is embedded in `scripts/inventory/init_IS_inventory_db.py`.
No external SQL file is needed. Survey and rule ingestion, item resolution,
dwelling resolution, partition inference and PMF population are implemented.
Schema v8 supplies storage and dependency invalidation for the new outputs.
The separately installed intermediate-output builders populate those tables
without a further schema change. Their reporting additions and the later IS
emissions snapshot remain subsequent stages. Empty new output tables immediately
after migration are expected; run `dwelling_outputs --apply` to populate them
from current PMFs and item properties.
