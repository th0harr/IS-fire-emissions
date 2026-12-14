# IS emissions: pooled comparison by inventory type

This reporting update adds one figure with four rows: fixed combustibles,
movable items, stored fuels and the whole-dwelling total. It extends the existing
IS emissions reporting layer, including the combined biogenic/fossil item plots
and blue total-CO2 plots.

## Install and run

Copy the archive contents into the existing `IS-fire-emissions` repository root,
preserving the `scripts/` and `docs/` paths and replacing the corresponding files.
It contains two updated reporting modules, the current shared colour definitions,
and updated documentation. It contains no database, local-path configuration or
development tests.

With the usual virtual environment active, regenerate the complete report:

```powershell
python -m scripts.fire.model_report --profile tom --db IS_inventory_db --stage all --write
```

For this plotting change, no database rebuild, schema migration, ingest or model
recalculation is required. The existing emissions snapshot must already be
available from the previously installed emissions layer.

The usual timestamped report directory now includes:

```text
emissions/emissions_pooled_by_inventory_type.png
emissions/emissions_pooled_by_inventory_type.pdf
```

The PNG is exported at 300 dpi and the PDF contains one vector figure page.
There are now nine emissions figure pairs and 27 figure pairs across all stages.
The default combined workbook retains its 29 worksheets.

## Figure interpretation

- The plot uses the stored pooled central-scenario means, in kg CO2 per
  representative dwelling. It does not average the settlement means or add
  emissions across the surveyed dwellings.
- Biogenic CO2 is dark green and fossil CO2 is dark red. Each bar-end label gives
  their combined mean in blue. The total row is separated and shaded.
- Means include valid item-absence zeros. The three inventory types retain their
  separately eligible samples. The total row shows all three sample sizes in
  fixed / movable / fuel order.
- The whole-dwelling result is the stored sum of the three category means.
  Category and whole-dwelling quartiles are not inferred from the item quartiles.
- Missing values are shown as unavailable; genuine zeros remain zero. The small
  biogenic contribution from stored fuels retains its true scale.

The figure is attached to the existing summary table's plotting settings, so
it adds no worksheet or statistical calculation. The workbook's emissions tab
and header colours remain green.

## Verification

The six existing reporting checks passed, and the complete reporting command
successfully exported 27 PNG/PDF pairs. The new PDF is one page and the figure
was visually checked. All 26 existing PNG files were identical to their previous
exports. All workbook cell values were unchanged except the report timestamp.
The database and saved emissions snapshot were byte-for-byte unchanged.

The supplied example figure was generated from the available validated model
snapshot. Run the reporting command locally to use your current saved results.
