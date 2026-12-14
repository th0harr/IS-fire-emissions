# Pre-model setup

Command cheat-sheet: copy the required commands into PowerShell individually.
The full workflow is listed first; previews and optional commands follow it.
Use the existing profile and input paths in `config/local_paths.yaml`.

The emissions update requires `scripts/inventory/output_validation.py` as well
as the files under `scripts/fire/`. Copy this helper into place before running
the model dispatcher.

1. Set-Location "C:\Users\s9812777\OneDrive\Documents\Code\Python3\IS-fire-emissions"
2. .\.venv\Scripts\Activate.ps1

# Full model workflow

--- initialise the inventory database, or migrate an existing database to schema v8 ---

3. python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db

--- ingest item/material inputs, dwelling survey and both resolution-rule workbooks ---

4. python -m scripts.ingest --profile tom --db IS_inventory_db --type vocab --scan --apply
5. python -m scripts.ingest --profile tom --db IS_inventory_db --type survey --scan --apply
6. python -m scripts.ingest --profile tom --db IS_inventory_db --type rules --scan --apply

--- resolve item properties, then dwelling geometry, quantities and eligibility ---

7. python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items --apply
8. python -m scripts.model --profile tom --db IS_inventory_db --type resolve_dwellings --apply

--- build item-quantity and dwelling-geometry PMFs and summaries ---

9. python -m scripts.model --profile tom --db IS_inventory_db --type inventory --apply

--- populate PMF-derived carbon stock, fuel load and fuel-load density ---

10. python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs --apply

--- register literature references, then save emissions scenarios from the stored carbon-stock results ---

11. python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply

--- check database status; this command can also be run after any earlier stage ---

12. python -m scripts.check_db_status --profile tom --db IS_inventory_db

--- export one combined workbook and all PNG/PDF figures ---

13. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write

# Preview individual stages

--- ingestion previews; omit --apply to leave the database unchanged ---

14. python -m scripts.ingest --profile tom --db IS_inventory_db --type vocab --scan
15. python -m scripts.ingest --profile tom --db IS_inventory_db --type survey --scan
16. python -m scripts.ingest --profile tom --db IS_inventory_db --type rules --scan

--- model previews; no saved model results ---

17. python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items
18. python -m scripts.model --profile tom --db IS_inventory_db --type resolve_dwellings
19. python -m scripts.model --profile tom --db IS_inventory_db --type inventory
20. python -m scripts.model --profile tom --db IS_inventory_db --type dwelling_outputs
21. python -m scripts.model --profile tom --db IS_inventory_db --type carbon_stock
22. python -m scripts.model --profile tom --db IS_inventory_db --type fuel_load
23. python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions

# Rebuild one intermediate output type

--- optional alternatives to rebuilding both types with dwelling_outputs ---

24. python -m scripts.model --profile tom --db IS_inventory_db --type carbon_stock --apply
25. python -m scripts.model --profile tom --db IS_inventory_db --type fuel_load --apply

Fuel-load density is calculated within `fuel_load`; there is no separate model
type called `fuel_load_density`. Rebuild emissions after rebuilding carbon stock.

# Individual or selected report stages

--- each command exports the selected workbook tables and figures ---

26. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --write
27. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage carbon_stock --write
28. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load --write
29. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load_density --write
30. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage fuel_load fuel_load_density --write
31. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage emissions --write

--- combined inventory outputs before an emissions result is available ---

32. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory carbon_stock fuel_load fuel_load_density --write

# Combined report output options

--- terminal summary only ---

33. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all

--- workbook only / figures only ---

34. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write tables
35. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write plots

--- display interactive figures without saving them ---

36. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --plots

# Item-count report output options

37. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory
38. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --plots
39. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --write tables
40. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage inventory --write plots

# Optional hypothetical multiple-dwelling fire

--- replace the saved emissions result with a 100-dwelling event example ---

41. python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --dwellings 100 --apply
42. python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write

This adds an `emissions_event` sheet. The other tables and plots remain per
dwelling. The assumed event size is independent of the survey sample size.

--- return to the default one-dwelling setting; regenerate the report afterwards ---

43. python -m scripts.model --profile tom --db IS_inventory_db --type fire_emissions --apply

# Rerun reminders and output locations

- For the current populated database, once the emissions scripts and helper are
  installed, commands 11 and 13 are sufficient to build emissions and export
  the combined report. Initialisation and ingestion need not be repeated solely
  to add emissions.
- After changing inputs or rules, rerun the affected ingestion and dependent
  modelling stages before reporting. The full workflow above refreshes every
  input and model stage in order.
- After changing only `DEFAULT_SCENARIOS` in
  `scripts/fire/emission_parameters.py`, repeat commands 11 and 13.
- After changing only report formatting, rerun the relevant report command.
- `--stage all` includes item quantities, carbon stock, fuel load, fuel-load
  density and emissions. Both `all` and `emissions` require a current applied
  emissions result.
- Emissions are saved automatically in
  `<database directory>/model_outputs/<database stem>_fire_emissions.json`.
  This is a generated model output; it needs no manual preparation. It is not
  listed as a table by `check_db_status`.
- The emissions apply command also registers its references in the existing
  `literature_sources` table. The parameter report uses `citation_key`; full
  bibliographic details and DOI links are held in that catalogue. Inventory
  data and calculated carbon/fuel tables are preserved.
- Reports are saved in a new `outputs/model_report_.../` directory. The workbook
  is `fire_model_report.xlsx`; figures are separated into `item_quantities/`,
  `carbon_stock/`, `fuel_load/`, `fuel_load_density/` and `emissions/`.
