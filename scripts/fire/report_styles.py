"""Shared presentation colours for the IS inventory-output report.

Worksheet tabs and table headers use the same opaque RGB colour. Fuel-load
density deliberately uses a lighter shade of the fuel-load purple. The plot
palettes retain the existing mean/conditional-range distinction.
"""
from __future__ import annotations


# Insertion order also defines the workbook's output-type ordering.
SHEET_TAB_COLOURS = {
    "general": "808080",
    "item": "4472C4",
    "carbon": "ED7D31",
    "fuel": "8064A2",
    "fuel_density": "B8A4CE",
    "emissions": "70AD47",
}

OUTPUT_TYPE_LABELS = {
    "general": "General",
    "item": "Item quantities",
    "inventory": "Item quantities",
    "carbon": "Carbon stock",
    "carbon_stock": "Carbon stock",
    "fuel": "Fuel load",
    "fuel_load": "Fuel load",
    "fuel_density": "Fuel-load density",
    "fuel_load_density": "Fuel-load density",
    "emissions": "Emissions",
}

PLOT_PALETTES = {
    "item": {
        "mean": "#263E57",
        "iqr": "#B8CDD9",
        "median": "#426B82",
        "stacked": ("#263E57", "#6D8EA5", "#B8CDD9"),
    },
    "carbon": {
        "mean": "#A94A0A",
        "iqr": "#F3C6A3",
        "median": "#BE681F",
        "stacked": ("#A94A0A", "#ED7D31", "#F3C6A3"),
    },
    "fuel": {
        "mean": "#5A3B7A",
        "iqr": "#D3C7E2",
        "median": "#8064A2",
        "stacked": ("#5A3B7A", "#8064A2", "#B8A4CE"),
    },
    "fuel_density": {
        "mean": "#7C6098",
        "iqr": "#E1D8EB",
        "median": "#957CAE",
        "stacked": ("#7C6098", "#B8A4CE", "#DDD0E8"),
    },
    "emissions": {
        # Total CO2 uses blue, distinct from the two carbon-origin series.
        # Workbook tabs/headers retain their separate emissions green above.
        "mean": "#245A91",
        "iqr": "#C7DAEF",
        "median": "#5B8FBD",
        "stacked": ("#245A91", "#598FC4", "#BCD4EB"),
        "scenarios": ("#BCD4EB", "#245A91", "#598FC4"),
    },
    "emissions_biogenic": {
        "mean": "#3F6F28",
        "iqr": "#D0E4C2",
        "median": "#82AB65",
    },
    "emissions_fossil": {
        "mean": "#963238",
        "iqr": "#F0CBCD",
        "median": "#CD858A",
    },
}


def sheet_output_type(sheet_name: str) -> str:
    """Classify specific prefixes before their broader parent prefix."""
    if sheet_name.startswith("fuel_density_"):
        return "fuel_density"
    prefix = sheet_name.split("_", 1)[0]
    return prefix if prefix in ("item", "carbon", "fuel", "emissions") else "general"
