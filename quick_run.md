# Pre-model setup
1. Set-Location "C:\Users\s9812777\OneDrive\Documents\Code\Python3\IS-fire-emissions"
2. .\.venv\Scripts\Activate.ps1

# Inventory
3.  python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
4.  python -m scripts.check_db_status --profile tom --db IS_inventory_db
5.  python -m scripts.ingest --profile tom --db IS_inventory_db --type vocab --scan --apply
6.  python -m scripts.ingest --profile tom --db IS_inventory_db --type rules --scan --apply
7.  python -m scripts.check_db_status --profile tom --db IS_inventory_db
8.  python -m scripts.model --profile tom --db IS_inventory_db --type resolve_items --apply
9.  python -m scripts.check_db_status --profile tom --db IS_inventory_db
10. python -m scripts.ingest --profile tom --db IS_inventory_db --type survey --scan --apply
11. python -m scripts.check_db_status --profile tom --db IS_inventory_db

