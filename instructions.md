# IS Fire Emissions — Run Instructions

Copy the relevant commands into the VS Code PowerShell terminal. Run all commands from the `IS-fire-emissions` project root, using the `tom` profile defined in `config/local_paths.yaml`.

This is a working list of commands, to be extended as each stage of the model is implemented and tested. Only implemented stages have runnable commands below.

---

## 0) Project environment

### Open the project directory and activate the environment

Run at the start of a session if VS Code has not already opened the correct folder and activated the virtual environment.

```powershell
Set-Location "C:\Users\s9812777\OneDrive\Documents\Code\Python3\IS-fire-emissions"
.\.venv\Scripts\Activate.ps1
```

### Create the virtual environment (first-time setup only)

Skip this if `.venv` already exists. Run from the project root.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Install dependencies after changes to `requirements.txt`

```powershell
python -m pip install -r requirements.txt
```

---

## 1) Initialise the IS inventory database

Create the blank operational schema in the database specified by `config/local_paths.yaml`.

```powershell
python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
```

This only needs to be run when creating a new database. Rerunning it on a recognised database leaves the existing schema and data unchanged; it is not a reset or rebuild command.

### Check database status

```powershell
python -m scripts.check_db_status --profile tom --db IS_inventory_db
```

Immediately after blank initialisation, expect schema version 1, all 13 operational tables to have zero rows, `Integrity check: ok` and `Foreign key violations: 0`. After ingestion, the row counts will reflect the populated tables. The status check is read-only and can be repeated at any stage.

---

## 2) Ingest item and material vocabulary

Pending implementation and testing. Commands to be added here.

## 3) Ingest dwelling survey

Pending implementation and testing. Commands to be added here.

## 4) Resolve dwelling inventories and calculate carbon stocks

Pending implementation and testing. Commands to be added here.

## 5) Inventory statistics and distributions

Deferred. Commands to be added when this stage is implemented.
