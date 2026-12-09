# Pre-model setup
1. Set-Location "C:\Users\s9812777\OneDrive\Documents\Code\Python3\IS-fire-emissions"
2. .\.venv\Scripts\Activate.ps1

# Inventory   
3. python -m scripts.inventory.init_IS_inventory_db --profile tom --db IS_inventory_db
4. python -m scripts.check_db_status --profile tom --db IS_inventory_db
