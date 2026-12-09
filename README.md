# IS fire emissions — initial database setup

This starter contains only the blank database initialisation and a read-only status check. The existing SF project is not needed or modified. Extract the contents into a new `IS-fire-emissions` folder. Review `config/local_paths.yaml` and `scripts/inventory/schema.sql` before running.

From the project root in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

The target is `<sharepoint_root>/IS_inventory_db/database/pooled_inventory.sqlite`. The initialiser creates missing directories, creates the schema in a transaction, refuses an unrecognised non-empty database and leaves an already initialised version-1 database unchanged. It does not ingest data. The cooperative lock is inherited from SF; do not use multiple concurrent writers on the synced folder.

The schema keeps the 48 current survey columns including unique text `case_id`, adds `dwelling_id`, `source_id`, `source_row` and `warning_codes`, and normalises constituent materials into `item_components`. `NULL` is allowed for unresolved masses, material properties, item references, counts and geometry. The numeric zero is not automatically converted to NULL. Ingest logic will validate references, partial contributions, component totals and formula caches. `sources.is_active` supports canonical workbook replacement while retaining file hashes and historical logs. Warning definitions, geometry parameters and assumed inventory are empty until needed. The warning `run_id` is a nullable placeholder until modelling run tracking is defined.

Vocabulary and survey ingestion, geometry and carbon-stock calculations, and statistical distributions are not implemented in this starter. Do not copy the original SF ingestion dispatcher unchanged: it imports SF-specific modules.
