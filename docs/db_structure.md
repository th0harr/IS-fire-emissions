# IS Inventory Database structure

Schema version 1 — operational input database, before ingestion or modelling.

```text
IS\_inventory\_db/
├─ raw/
│  └─ surveys/
│     └─ dwelling\_survey.xlsx             # Standardised dwelling survey
│
├─ config/
│  └─ vocab/
│     └─ IS\_item\_material\_inputs\_v4.xlsx  # Item, material and geometry definitions
│
└─ database/
   ├─ pooled\_inventory.sqlite            # Main IS SQLite database
   │  ├─ sources                    # Source workbook metadata and version tracking
   │  │  ├─ source\_id \[PK]                             # Unique source identifier (SHA-256 file hash)
   │  │  ├─ data\_source\_type                           # Input type: vocab / survey
   │  │  ├─ source\_description                         # Brief description of dataset
   │  │  ├─ source\_org                                 # Organisation providing data, if applicable
   │  │  ├─ file\_name                                  # Original workbook filename
   │  │  ├─ file\_path                                  # Local workbook path
   │  │  ├─ url                                        # Source URL, if applicable
   │  │  ├─ date\_collected                             # Original data collection date
   │  │  ├─ date\_imported\_utc                          # Timestamp of database import (UTC)
   │  │  ├─ notes                                      # Additional source metadata
   │  │  └─ is\_active                                  # Active source version: 1 = active, 0 = inactive (default 1)
   │  │
   │  ├─ ingest\_log                 # Ingestion records for auditing
   │  │  ├─ ingest\_id \[PK]                             # Unique ingestion log identifier (autoincrement)
   │  │  ├─ source\_id \[FK]                             # Link to sources.source\_id; NULL if source removed
   │  │  ├─ data\_source\_type                           # Type of data ingested
   │  │  ├─ action                                     # Ingestion action performed
   │  │  ├─ status                                     # Success / failure status
   │  │  ├─ message                                    # Log message or error summary
   │  │  ├─ started\_utc                                # Ingestion start timestamp (UTC)
   │  │  ├─ finished\_utc                               # Ingestion end timestamp (UTC)
   │  │  ├─ rows\_inserted                              # Number of rows inserted
   │  │  └─ rows\_deleted                               # Number of rows deleted
   │  │
   │  ├─ literature\_sources         # Literature references from the sources worksheet
   │  │  ├─ citation\_key \[PK]                          # Unique literature citation identifier
   │  │  ├─ author                                     # Author(s) of the reference
   │  │  ├─ year                                       # Publication year
   │  │  ├─ title                                      # Title of the reference
   │  │  ├─ URL                                        # Reference URL
   │  │  └─ source\_id \[FK]                             # Link to the ingested vocabulary workbook in sources
   │  │
   │  ├─ materials                  # Material properties from the materials worksheet
   │  │  ├─ material\_name \[PK]                         # Internal material identifier
   │  │  ├─ material\_description                       # User-facing material description
   │  │  ├─ density\_kg\_m3                              # Material density (kg/m³); must be positive if known
   │  │  ├─ kgC\_kg                                     # Carbon mass per kg of material (kgC/kg), as supplied
   │  │  ├─ ratio\_fossil                               # Fossil fraction of material carbon
   │  │  ├─ ratio\_biog                                 # Biogenic fraction of material carbon
   │  │  ├─ density\_basis                              # Basis of reported material density
   │  │  ├─ carbon\_dry\_kgC\_kg                          # Carbon mass per kg of dry material (kgC/kg)
   │  │  ├─ dry\_matter\_fraction                        # Dry mass fraction of material
   │  │  ├─ notes                                      # Material-level notes
   │  │  ├─ source                                     # Literature citation text from workbook
   │  │  └─ source\_id \[FK]                             # Link to the ingested vocabulary workbook in sources
   │  │
   │  ├─ item\_dictionary            # Item definitions from the items worksheet
   │  │  ├─ item\_name \[PK]                             # Internal item identifier
   │  │  ├─ item\_description                           # User-facing item description
   │  │  ├─ type                                       # item\_movable / item\_fixed / item\_fuel
   │  │  ├─ item\_mass\_kg                               # Reference mass (kg per reference\_unit)
   │  │  ├─ reference\_unit                             # Quantity unit: item / m2 / m / L / kg
   │  │  ├─ source                                     # Literature citation text from workbook
   │  │  ├─ notes                                      # Item-level notes
   │  │  ├─ status                                     # Status of the item definition, as supplied
   │  │  └─ source\_id \[FK]                             # Link to the ingested vocabulary workbook in sources
   │  │
   │  ├─ item\_components            # Normalised constituent materials from the items worksheet
   │  │  ├─ item\_name \[PK, FK]                         # Link to item\_dictionary.item\_name; part of composite PK
   │  │  ├─ component\_number \[PK]                      # Component index (1 or greater); part of composite PK
   │  │  ├─ component\_name                             # Component description
   │  │  ├─ material\_name \[FK]                         # Link to materials.material\_name; NULL if unresolved
   │  │  └─ mass\_contribution                          # Fraction of item reference mass attributable to component
   │  │
   │  ├─ fixed\_geometry             # Reference geometry and masses for fixed items
   │  │  ├─ item\_name \[PK, FK]                         # Link to item\_dictionary.item\_name
   │  │  ├─ material\_name \[FK]                         # Link to materials.material\_name
   │  │  ├─ geometry\_method                            # Method used to derive reference mass
   │  │  ├─ thickness\_m                                # Material or layer thickness (m)
   │  │  ├─ coverage\_fraction                          # Fraction of reference area covered
   │  │  ├─ stud\_width\_m                               # Framing member width (m)
   │  │  ├─ stud\_depth\_m                               # Framing member depth (m)
   │  │  ├─ reference\_unit                             # Unit for reference mass calculation
   │  │  ├─ density\_kg\_m3                              # Material density used in geometry calculation (kg/m³)
   │  │  ├─ mass\_kg\_per\_reference\_unit                 # Calculated mass per reference unit (kg)
   │  │  ├─ source                                     # Literature citation text from workbook
   │  │  └─ notes                                      # Geometry calculation notes
   │  │
   │  ├─ settlements                # Settlement vocabulary derived from dwelling survey
   │  │  ├─ settlement\_code \[PK]                       # Unique internal settlement identifier
   │  │  └─ settlement\_name                            # Settlement name as supplied
   │  │
   │  ├─ dwelling\_observations      # Standardised dwelling survey (one row per case)
   │  │  ├─ dwelling\_id \[PK]                           # Internal dwelling observation identifier
   │  │  ├─ source\_id \[FK]                             # Link to the ingested survey workbook in sources
   │  │  ├─ source\_row                                 # Original Excel row number (header is row 1)
   │  │  ├─ case\_id \[UNIQUE]                           # Unique survey case ID; final four digits retain padded form\_id
   │  │  ├─ settlement\_name \[FK]                       # Settlement name; paired FK to settlements
   │  │  ├─ settlement\_code \[FK]                       # Settlement code; paired FK to settlements
   │  │  ├─ area\_floor\_m2                              # Dwelling floor area (m²)
   │  │  ├─ wall\_ext\_area\_m2                           # External wall area (m²)
   │  │  ├─ wall\_int\_area\_m2                           # Internal wall area (m²)
   │  │  ├─ wall\_ext\_cladding\_item\_name \[FK]           # External wall cladding item
   │  │  ├─ wall\_ext\_frame\_item\_name \[FK]              # External wall framing item
   │  │  ├─ wall\_int\_cladding\_item\_name \[FK]           # Internal wall cladding item
   │  │  ├─ wall\_int\_wooden\_frame                      # Surveyed internal wooden-frame response
   │  │  ├─ wall\_int\_frame\_item\_name \[FK]              # Internal wall framing item
   │  │  ├─ floor\_covering\_item\_name \[FK]              # Floor covering item
   │  │  ├─ roof\_covering\_item\_name \[FK]               # Roof covering item
   │  │  ├─ roof\_frame\_item\_name \[FK]                  # Roof framing item
   │  │  ├─ tyres\_roof\_count                           # Number of tyres on roof
   │  │  ├─ mattress\_count                             # Number of mattresses
   │  │  ├─ mattress\_item\_name \[FK]                    # Mattress item variant
   │  │  ├─ wardrobe\_count                             # Number of wardrobes
   │  │  ├─ wardrobe\_item\_name \[FK]                    # Wardrobe item variant
   │  │  ├─ cupboard\_count                             # Number of cupboards
   │  │  ├─ cupboard\_item\_name \[FK]                    # Cupboard item variant
   │  │  ├─ sofa\_count                                 # Number of sofas
   │  │  ├─ sofa\_item\_name \[FK]                        # Sofa item variant
   │  │  ├─ table\_count                                # Number of tables
   │  │  ├─ table\_item\_name \[FK]                       # Table item variant
   │  │  ├─ chair\_count                                # Number of chairs
   │  │  ├─ chair\_item\_name \[FK]                       # Chair item variant
   │  │  ├─ sideboard\_count                            # Number of sideboards
   │  │  ├─ sideboard\_item\_name \[FK]                   # Sideboard item variant
   │  │  ├─ cooker\_count                               # Number of cookers
   │  │  ├─ cooker\_item\_name \[FK]                      # Cooker item variant
   │  │  ├─ bed\_frame\_count                            # Number of bed frames
   │  │  ├─ bed\_frame\_item\_name \[FK]                   # Bed frame item variant
   │  │  ├─ fridge\_freezer\_count                       # Number of fridges / freezers
   │  │  ├─ tv\_computer\_count                          # Number of TVs / computers
   │  │  ├─ other\_electrical\_count                     # Number of other electrical items
   │  │  ├─ cooking\_energy\_source                      # Cooking energy source as supplied
   │  │  ├─ cooking\_fuel\_item\_name \[FK]                # Mapped cooking fuel item
   │  │  ├─ cooking\_fuel\_quantity                      # Cooking fuel quantity (item reference unit)
   │  │  ├─ heating\_energy\_source                      # Heating energy source as supplied
   │  │  ├─ heating\_fuel\_item\_name \[FK]                # Mapped heating fuel item
   │  │  ├─ heating\_fuel\_quantity                      # Heating fuel quantity (item reference unit)
   │  │  ├─ lighting\_energy\_source                     # Lighting energy source as supplied
   │  │  ├─ lighting\_fuel\_item\_name \[FK]               # Mapped lighting fuel item
   │  │  ├─ lighting\_fuel\_quantity                     # Lighting fuel quantity (item reference unit)
   │  │  ├─ other\_energy\_source                        # Other energy source as supplied
   │  │  ├─ other\_fuel\_item\_name \[FK]                  # Mapped other fuel item
   │  │  ├─ other\_fuel\_quantity                        # Other fuel quantity (item reference unit)
   │  │  └─ warning\_codes                              # Record-level ingestion warning codes
   │  │
   │  ├─ geometry\_parameters        # General dwelling geometry assumptions (initially empty)
   │  │  ├─ parameter\_name \[PK]                        # Unique geometry parameter identifier
   │  │  ├─ value                                      # Numerical parameter value
   │  │  ├─ unit                                       # Parameter unit
   │  │  ├─ source                                     # Source or reference supporting parameter
   │  │  └─ notes                                      # Parameter assumptions and notes
   │  │
   │  ├─ assumed\_inventory          # Additional assumed inventory (initially empty)
   │  │  ├─ assumed\_item\_id \[PK]                       # Unique assumed inventory row identifier
   │  │  ├─ item\_name \[FK]                             # Link to item\_dictionary.item\_name
   │  │  ├─ count\_assumed                              # Assumed item quantity
   │  │  ├─ dependency                                 # Dependency identifier, if applicable
   │  │  ├─ dependency\_type                            # Type of dependency
   │  │  ├─ dependency\_quantifier                      # Non-negative dependency multiplier
   │  │  └─ assumption\_notes                           # Description of the assumption
   │  │
   │  ├─ warning\_definitions        # Controlled warning vocabulary (initially empty)
   │  │  ├─ warning\_code \[PK]                          # Unique warning identifier
   │  │  ├─ warning\_category                           # Warning category
   │  │  ├─ warning\_severity                           # Warning severity
   │  │  └─ warning\_description                        # Standard warning description
   │  │
   │  └─ warnings                   # Record-specific ingestion and future modelling warnings
   │     ├─ warning\_id \[PK]                            # Unique warning record identifier (autoincrement)
   │     ├─ ingest\_id \[FK]                             # Link to ingest\_log.ingest\_id, if applicable
   │     ├─ run\_id                                     # Future model run identifier; no FK yet
   │     ├─ stage                                      # Processing stage generating the warning
   │     ├─ dwelling\_id \[FK]                           # Link to dwelling\_observations.dwelling\_id, if applicable
   │     ├─ case\_id                                    # Original case ID retained for historical reconciliation
   │     ├─ source\_id \[FK]                             # Link to sources.source\_id, if applicable
   │     ├─ source\_row                                 # Original workbook row number, if applicable
   │     ├─ item\_name                                  # Associated item identifier, if applicable (not a FK)
   │     ├─ warning\_category                           # Warning category
   │     ├─ warning\_code \[FK]                          # Link to warning\_definitions.warning\_code
   │     ├─ warning\_severity                           # Severity of the generated warning
   │     ├─ warning\_description                        # Record-specific warning description
   │     └─ resolution                                 # Assumption or correction applied, if any
   │
   └─ pooled\_inventory.lock              # Cooperative write lock, present when active
```

## Schema notes

* `\[PK]` = primary key; `\[FK]` = foreign key; `\[UNIQUE]` = unique field. `item\_components` has a composite primary key (`item\_name`, `component\_number`).
* `sources` records ingested workbook provenance; `literature\_sources` records bibliographic references. The vocabulary `source` fields retain citation text rather than acting as foreign keys to `literature\_sources`.
* One active canonical source is permitted per input type (`vocab` or `survey`). Previously ingested source records can remain inactive.
* `dwelling\_observations` retains the 48 survey columns and adds four database fields (`dwelling\_id`, `source\_id`, `source\_row`, `warning\_codes`). Both `case\_id` and the pair (`source\_id`, `source\_row`) are unique. `case\_id` is stored as text to preserve its formatting.
* The pair (`settlement\_code`, `settlement\_name`) in `dwelling\_observations` references the corresponding unique pair in `settlements`. All survey fields ending in `\_item\_name` reference `item\_dictionary.item\_name`.
* Deleting an item definition cascades to its `item\_components` and `fixed\_geometry` rows; referenced survey observations and assumed inventory must be resolved before the item can be deleted. The relevant vocabulary and settlement foreign keys support cascading key updates.
* Unknown numerical or item/material values can be `NULL` where the schema permits. Zero remains distinct from `NULL`. The schema checks numerical ranges (including non-negative counts, masses and quantities, positive densities, and fractions between 0 and 1), but ingestion must validate integer counts, component mass-fraction totals and other cross-field consistency.
* `geometry\_parameters`, `assumed\_inventory` and `warning\_definitions` are initially empty. The `warnings.run\_id` field is reserved for future modelling; there is currently no model-run table or foreign key for it. Historical warnings retain case and source-row provenance if a dwelling observation is removed.
* All 13 operational tables are empty after initialisation. Geometry resolution, material/carbon-stock calculation and statistical output tables will be added later.

The authoritative SQL definition is `scripts/inventory/schema.sql`. This document describes that schema; it does not introduce new database fields or modify the SQL.

