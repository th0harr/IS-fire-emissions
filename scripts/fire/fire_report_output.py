from __future__ import annotations

"""Excel and output-folder helpers for ``scripts.fire.model_report``.

Adapted from the SF report writer. This module is presentation-only: it receives
report-ready tables and writes one formatted Excel workbook. It does not query
SQLite, calculate statistics or change the model's zero/missing conventions.
"""

from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from textwrap import wrap
from typing import Any, Iterable, Optional, Sequence

from scripts.fire.report_styles import (
    OUTPUT_TYPE_LABELS, SHEET_TAB_COLOURS, sheet_output_type,
)


# Keep the SF summary name, filename and output-folder conventions. Inventory
# sections have explicit worksheet names so their differing units stay visible.
SHEET_REPORT_SUMMARY = "Report summary"
SHEET_INVENTORY = "Inventory"
TABLE_WORKSHEETS = {
    "inventory_fixed_mean": "item_fixed",
    "inventory_movable_mean": "item_movable",
    "inventory_fuel_mean": "item_fuel",
    "inventory_item_summary": "item_pooled",
    "inventory_item_statistics": "item_all_stats",
    "inventory_dwelling_summary": "Dwelling geometry",
    "carbon_scope_summary": "carbon_summary",
    "carbon_item_summary": "carbon_pooled",
    "carbon_item_statistics": "carbon_all_stats",
    "fuel_scope_summary": "fuel_summary",
    "fuel_item_summary": "fuel_pooled",
    "fuel_item_statistics": "fuel_all_stats",
    "fuel_density_summary": "fuel_density_summary",
}


LABEL_COLUMNS = {
    "item_label", "item_name", "item_category", "reference_unit", "unit",
    "settlement_code", "settlement_label", "settlement_name",
    "geometry_parameter", "geometry_label", "parameter_label", "parameter",
    "statistic", "statistic_label", "category_label", "scope_label",
    "inventory_scope", "output_unit", "carbon_component", "result_status",
    "scenario", "scenario_label", "CO_status", "uncertainty_type",
}
# Freeze the identifying columns at the start of each table. Status and notes
# can occur after its numeric fields and must not freeze the whole worksheet.
FREEZE_LABEL_COLUMNS = LABEL_COLUMNS - {"result_status"}
# Keep long audit text intact without stretching every numerical data row.
# Excel's formula bar still exposes the complete value when the cell is selected.
UNWRAPPED_TEXT_COLUMNS = {"notes", "build_id", "created_at_utc", "input_signature"}
WORKBOOK_FONT = "Calibri"  # Retain the SF workbook's Excel font family.
COMMENT_AUTHOR = "Fire Emissions"


def _sheet_output_type(sheet_name: str) -> str:
    """Backward-compatible alias for the shared prefix classifier."""
    return sheet_output_type(sheet_name)


def _styles_for_sheet(ws: Any, styles: dict[str, Any]) -> dict[str, Any]:
    """Keep a sheet's tab and its table header cells exactly the same colour."""
    from openpyxl.styles import Font, PatternFill

    group = _sheet_output_type(ws.title)
    rgb = SHEET_TAB_COLOURS[group]
    colour = "FF" + rgb
    ws.sheet_properties.tabColor = colour
    # A pale version of the same colour distinguishes the sample-size row.
    tint = "FF" + "".join(f"{round(0.18 * int(rgb[i:i + 2], 16) + 0.82 * 255):02X}"
                          for i in (0, 2, 4))
    return {
        **styles,
        "header_fill": PatternFill("solid", fgColor=colour),
        "subheader_fill": PatternFill("solid", fgColor=tint),
        "header_font": Font(name=WORKBOOK_FONT, size=10, bold=True,
                            color="FFFFFF" if group in ("item", "fuel") else "000000"),
    }


def create_report_run_directory(
    output_root: str | Path,
    *,
    created_at_utc: Optional[datetime] = None,
) -> Path:
    """Create ``model_report_YYYY_MM_DD_HHMM``, with _02/_03 on collision."""
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    now_utc = created_at_utc or datetime.now(timezone.utc)
    if now_utc.tzinfo is not None:
        now_utc = now_utc.astimezone(timezone.utc)
    base_name = now_utc.strftime("model_report_%Y_%m_%d_%H%M")
    suffix = 1
    while True:
        name = base_name if suffix == 1 else f"{base_name}_{suffix:02d}"
        candidate = output_root / name
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            suffix += 1


def grouping_suffix(groupings: Sequence[str]) -> str:
    """Return the SF filename suffix for the requested grouping hierarchy."""
    cleaned = [
        str(value).strip().lower().replace(" ", "_")
        for value in groupings
        if str(value).strip() and str(value).strip().lower() != "none"
    ]
    return "" if not cleaned else "_by_" + "_".join(cleaned)


def workbook_filename(groupings: Sequence[str]) -> str:
    """Return the stable workbook filename used inside one report folder."""
    return f"fire_model_report{grouping_suffix(groupings)}.xlsx"


def _format_optional_count(value: Any) -> str:
    if value is None:
        return "not available"
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _tables_by_name(report_tables: Iterable[Any]) -> dict[str, Any]:
    return {str(table.name): table for table in report_tables}


def _style_sheet_defaults(ws: Any) -> None:
    """Apply the shared SF appearance and a readable landscape print setup."""
    from openpyxl.worksheet.page import PageMargins

    ws.sheet_view.showGridLines = False
    ws.freeze_panes = None
    ws.sheet_format.defaultRowHeight = 14
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.25, bottom=0.25)


def _text_height(value: Any, width: float) -> float:
    """Allow wrapped labels and notes enough height at the chosen width."""
    available = max(1, int(width - 2))
    lines = sum(max(1, len(wrap(line, width=available)))
                for line in _safe_text(value).split("\n"))
    return max(14, 14 * lines)


def _write_context_row(
    ws: Any, *, row: int, text: str, columns: int, styles: dict[str, Any],
    font_key: str = "italic_font",
) -> None:
    """Place section prose across the otherwise empty row, outside the table."""
    from openpyxl.utils import get_column_letter

    cell = ws.cell(row=row, column=1, value=text)
    cell.font = styles[font_key]
    cell.alignment = styles["wrap_alignment"]
    if columns > 1:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=columns)
    width = sum(ws.column_dimensions[get_column_letter(i)].width or 13
                for i in range(1, columns + 1))
    minimum_height = {"section_font": 19, "report_font": 23, "sheet_font": 21}.get(font_key, 14)
    ws.row_dimensions[row].height = max(_text_height(text, width), minimum_height)


def _write_label_value_rows(
    ws: Any,
    *,
    start_row: int,
    rows: Sequence[tuple[str, Any]],
    styles: dict[str, Any],
) -> int:
    """Write metadata-style label/value rows and return the next free row."""
    row_number = start_row
    for label, value in rows:
        # Source-table lists are metadata text; all actual counts stay numeric.
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(item) for item in value)
        label_cell = ws.cell(row=row_number, column=1, value=label)
        value_cell = ws.cell(row=row_number, column=2, value=value)
        label_cell.font = styles["label_font"]
        label_cell.alignment = styles["wrap_alignment"]
        value_cell.font = styles["body_font"]
        value_cell.alignment = styles["wrap_alignment"]
        _apply_numeric_format(value_cell, value)
        if isinstance(value, datetime):
            value_cell.number_format = "yyyy-mm-dd hh:mm:ss"
        ws.row_dimensions[row_number].height = max(
            _text_height(label, ws.column_dimensions["A"].width),
            _text_height(value, ws.column_dimensions["B"].width),
        )
        row_number += 1
    return row_number


def _apply_numeric_format(cell: Any, value: Any) -> None:
    """Keep numbers numeric and show small positive means as positive values."""
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        cell.number_format = "#,##0"
    elif isinstance(value, float):
        # Six optional decimals retain values such as 0.0024. Extremely small
        # non-zero values use scientific notation instead of appearing as zero.
        if value.is_integer():
            cell.number_format = "#,##0"
        else:
            cell.number_format = ("0.######E+00" if 0 < abs(value) < 0.000001
                                  else "#,##0.######")


def _set_section_widths(
    ws: Any,
    *,
    start_row: int,
    end_row: int,
    columns: Sequence[str],
) -> None:
    """Fit labels while keeping numeric comparison columns compact."""
    from openpyxl.utils import get_column_letter

    for column_index, column_name in enumerate(columns, start=1):
        longest_text = 0
        longest_number = 0
        for row_number in range(start_row + 1, end_row + 1):
            value = ws.cell(row=row_number, column=column_index).value
            if isinstance(value, str):
                longest_text = max(longest_text, max(map(len, value.split("\n"))))
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                longest_number = max(longest_number, len(f"{value:,.6f}".rstrip("0").rstrip(".")))
        if column_name in {"reference_unit", "unit", "output_unit"}:
            width = 11
        elif column_name == "build_id":
            width = 34
        elif column_name == "created_at_utc":
            width = 24
        elif column_name == "input_signature":
            width = 36
        elif column_name == "parameter_value":
            width = 100
        elif column_name == "citation_key":
            width = min(max(longest_text + 2, 18), 26)
        elif column_name in {"item_label", "item_name", "geometry_label", "parameter_label",
                             "statistic_label", "scope_label"}:
            width = min(max(longest_text + 2, 30), 42)
        elif column_name in LABEL_COLUMNS:
            width = min(max(longest_text + 2, 18), 30)
        elif column_name in {"omit_reason", "calculation_notes", "warning_text", "description", "notes"}:
            width = min(max(longest_text + 2, 32), 60)
        else:
            width = min(max(longest_text + 2, longest_number + 2, 13), 20)
        letter = get_column_letter(column_index)
        ws.column_dimensions[letter].width = max(ws.column_dimensions[letter].width or 0, width)


def _write_report_table_section(
    ws: Any,
    *,
    start_row: int,
    report_table: Any,
    styles: dict[str, Any],
    extra_text_rows: Sequence[str] = (),
) -> int:
    """Write the SF title/context/header/rows section and return its next row.

    Column labels are presentation text only. Values retain their native types.
    ``cell_notes`` keys use zero-based indexes into ``report_table.rows`` and
    machine column names, including the sample-size row when present.
    """
    from openpyxl.comments import Comment
    from openpyxl.styles import Border, Side
    from openpyxl.utils import get_column_letter

    columns = list(report_table.columns)
    rows = list(report_table.rows)
    labels = getattr(report_table, "column_labels", {}) or {}
    cell_notes = getattr(report_table, "cell_notes", {}) or {}
    span = max(1, len(columns))
    row_number = start_row
    context_rows: list[tuple[int, str, str]] = [
        (row_number, str(report_table.title), "section_font")
    ]
    row_number += 1

    text_rows: list[str] = []
    if getattr(report_table, "description", None):
        text_rows.append(str(report_table.description))
    text_rows.extend(str(value) for value in getattr(report_table, "summary_lines", []))
    text_rows.extend(str(value) for value in extra_text_rows)
    applied = list(getattr(report_table, "applied_groupings", []))
    skipped = list(getattr(report_table, "skipped_groupings", []))
    if applied:
        text_rows.append("Applied groupings: " + " > ".join(applied))
    if skipped:
        text_rows.append("Skipped groupings: " + ", ".join(skipped))
    incident_count = getattr(report_table, "incident_count", None)
    if incident_count is not None:
        label = getattr(report_table, "incident_count_label", "Modelled fire events")
        text_rows.append(f"{label} = {int(incident_count):,}")
    for text in text_rows:
        context_rows.append((row_number, text, "italic_font"))
        row_number += 1
    row_number += 1

    header_row = row_number
    for column_index, column_name in enumerate(columns, start=1):
        cell = ws.cell(row=header_row, column=column_index,
                       value=labels.get(column_name, column_name))
        cell.font = styles["header_font"]
        cell.fill = styles["header_fill"]
        cell.alignment = styles["header_alignment"]
        cell.border = styles["header_border"]
    row_number += 1
    body_border = Border(bottom=Side(style="hair", color="E4EBF1"))

    for source_index, source_row in enumerate(rows):
        sample_size = source_row.get("_row_type") == "sample_size"
        for column_index, column_name in enumerate(columns, start=1):
            value = source_row.get(column_name)
            cell = ws.cell(row=row_number, column=column_index, value=value)
            cell.font = styles["label_font"] if sample_size else styles["body_font"]
            _apply_numeric_format(cell, value)
            if column_name == "occurrence_probability" and value is not None:
                cell.number_format = "0.0%"
            if column_name in UNWRAPPED_TEXT_COLUMNS:
                cell.alignment = styles["text_alignment"]
            else:
                cell.alignment = (styles["wrap_alignment"] if column_name in LABEL_COLUMNS
                                  or isinstance(value, str) else styles["number_alignment"])
            cell.border = body_border
            if sample_size:
                cell.fill = styles["subheader_fill"]
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    cell.number_format = "#,##0"
            note = cell_notes.get((source_index, column_name))
            if note:
                cell.comment = Comment(str(note), COMMENT_AUTHOR)
                cell.comment.width = 340
                cell.comment.height = max(80, 14 * ceil(len(str(note)) / 48))
        row_number += 1

    if not rows:
        context_rows.append((row_number, "No rows were returned.", "italic_font"))
        row_number += 1

    _set_section_widths(ws, start_row=header_row,
                        end_row=max(header_row, row_number - 1), columns=columns)
    for table_row in range(header_row, row_number):
        height = 14
        for column_index in range(1, len(columns) + 1):
            cell = ws.cell(row=table_row, column=column_index)
            if isinstance(cell.value, str) and cell.alignment.wrap_text:
                width = ws.column_dimensions[get_column_letter(column_index)].width
                height = max(height, _text_height(cell.value, width))
        ws.row_dimensions[table_row].height = height
    for context_row, text, font_key in context_rows:
        _write_context_row(ws, row=context_row, text=text, columns=span,
                           styles=styles, font_key=font_key)

    filterable = getattr(report_table, "filterable", False) or str(report_table.name).endswith(
        ("_item_summary", "_item_statistics")
    )
    if filterable and columns:
        # These flat audit tables have no sample-size row. Keep notes outside
        # the sortable/filterable header-and-data rectangle.
        ws.auto_filter.ref = (
            f"A{header_row}:{get_column_letter(len(columns))}{header_row + len(rows)}"
        )

    if ws.freeze_panes is None and columns:
        label_column = 0
        for index, name in enumerate(columns, start=1):
            if name not in FREEZE_LABEL_COLUMNS:
                break
            label_column = index
        label_column = max(label_column, 1)
        sample_rows = 0
        for row in rows:
            if row.get("_row_type") != "sample_size":
                break
            sample_rows += 1
        frozen_through = header_row + sample_rows
        ws.freeze_panes = f"{get_column_letter(label_column + 1)}{frozen_through + 1}"
        ws.print_title_rows = f"1:{frozen_through}"

    notes = getattr(report_table, "notes", []) or []
    if isinstance(notes, str):
        notes = [notes]
    if notes:
        row_number += 1
        for note in notes:
            _write_context_row(ws, row=row_number, text=str(note), columns=span, styles=styles)
            row_number += 1
    return row_number + 1


def write_report_workbook(
    result: Any,
    *,
    output_dir: str | Path,
    created_at_utc: Optional[datetime] = None,
) -> Path:
    """Write an IS report summary and every requested ReportTable worksheet.

    The report builder owns the statistics and selected tables. Tables sharing
    a worksheet name are appended as sections, preserving their input order.
    """
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, Side
        from openpyxl.workbook.properties import CalcProperties
        from openpyxl.utils import get_column_letter
    except ImportError as exc:  # pragma: no cover - local environment dependent
        raise RuntimeError(
            "Excel table output requires openpyxl. Install it in the active "
            "Python environment before using '--write tables'."
        ) from exc

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    now_utc = created_at_utc or datetime.now(timezone.utc)
    if now_utc.tzinfo is not None:
        now_utc = now_utc.astimezone(timezone.utc)
    workbook_path = output_dir / workbook_filename(result.requested_groupings)
    wb = Workbook()
    wb.remove(wb.active)
    wb.calculation = CalcProperties(calcMode="autoNoTable", iterate=True,
                                    iterateCount=100, iterateDelta=0.001)
    wb.properties.title = "Informal Settlements model report"
    wb.properties.subject = "Item quantities, carbon stocks, fuel loads, fuel-load density and CO2 emission scenarios"
    wb.properties.creator = "Fire Emissions"

    thin_blue = Side(style="thin", color="9EBDD1")
    styles = {
        "report_font": Font(name=WORKBOOK_FONT, bold=True, size=16, color="1F4E78"),
        "sheet_font": Font(name=WORKBOOK_FONT, bold=True, size=14, color="1F4E78"),
        "section_font": Font(name=WORKBOOK_FONT, bold=True, size=12, color="1F4E78"),
        "body_font": Font(name=WORKBOOK_FONT, size=10),
        "label_font": Font(name=WORKBOOK_FONT, size=10, bold=True),
        "italic_font": Font(name=WORKBOOK_FONT, size=10, italic=True, color="666666"),
        "header_alignment": Alignment(horizontal="center", vertical="center", wrap_text=True),
        "body_alignment": Alignment(vertical="center"),
        "text_alignment": Alignment(horizontal="left", vertical="center", wrap_text=False),
        "number_alignment": Alignment(horizontal="right", vertical="center"),
        "wrap_alignment": Alignment(horizontal="left", vertical="center", wrap_text=True),
        "header_border": Border(top=thin_blue, bottom=thin_blue,
                                left=Side(style="thin", color="FFFFFF"),
                                right=Side(style="thin", color="FFFFFF")),
    }

    # ------------------------------------------------------------------
    # 1. Report summary (input and model-output metadata)
    # ------------------------------------------------------------------
    ws = wb.create_sheet(SHEET_REPORT_SUMMARY)
    _style_sheet_defaults(ws)
    summary_styles = _styles_for_sheet(ws, styles)
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 100
    _write_context_row(ws, row=1, text="Informal Settlements model report",
                       columns=2, styles=summary_styles, font_key="report_font")
    # This metadata-only sheet has no table-header row; colour its title band.
    ws["A1"].font = Font(name=WORKBOOK_FONT, bold=True, size=16, color="000000")
    for cell in ws[1][:2]:
        cell.fill = summary_styles["header_fill"]
    ws.row_dimensions[1].height = 23
    metadata = result.metadata
    metadata_rows = [
        ("Report created (UTC)", now_utc.replace(tzinfo=None)),
        ("Database", str(result.db_path)),
        ("Model name", metadata.get("model_name")),
        ("Schema version", metadata.get("schema_version")),
        ("Reported outputs", metadata.get("report_stages", result.requested_stages)),
        ("Surveyed dwellings", metadata.get("surveyed_dwellings")),
        ("Resolved dwellings", metadata.get("resolved_dwellings")),
        ("Settlements", metadata.get("settlement_count")),
        ("Inventory items", metadata.get("inventory_item_count")),
        ("Fixed inventory eligible (n)", metadata.get("eligible_fixed")),
        ("Movable inventory eligible (n)", metadata.get("eligible_movable")),
        ("Stored fuel eligible (n)", metadata.get("eligible_fuel")),
        ("Valid floor area eligible (n)", metadata.get("eligible_floor_area")),
        ("Units", ", ".join(result.units)),
        ("Statistic convention", metadata.get("statistic_convention")),
        ("Pooled weighting", metadata.get("pooled_weighting")),
        ("Eligibility", metadata.get("eligibility_note")),
        ("Blank and zero values", metadata.get("blank_values")),
        ("Geometry", metadata.get("geometry_note")),
        ("Validation", metadata.get("validation")),
        ("Source tables", metadata.get("source_tables")),
    ]
    if metadata.get("density_note"):
        metadata_rows.append(("Fuel-load density", metadata["density_note"]))
    if metadata.get("presence_note"):
        metadata_rows.append(("Conditional output statistics", metadata["presence_note"]))
    for key, label in (
        ("emissions_note", "CO2 emission method"),
        ("emissions_presence_note", "CO2 conditional statistics"),
        ("emissions_scenario_note", "Emission scenario interpretation"),
        ("emissions_affected_dwellings", "Affected dwellings for event scenario"),
    ):
        if metadata.get(key) is not None:
            metadata_rows.append((label, metadata[key]))
    for record in metadata.get("output_provenance", []):
        kind = record.get("output_type", "Output")
        label = OUTPUT_TYPE_LABELS.get(kind, str(kind).replace("_", " ").capitalize())
        metadata_rows.extend([
            (f"{label}: build identifier", record.get("build_id")),
            (f"{label}: built (UTC)", record.get("created_at_utc")),
            (f"{label}: input signature", record.get("input_signature")),
        ])
    for table_name, counts in metadata.get("output_statuses", {}).items():
        if isinstance(counts, dict):
            for status, count in counts.items():
                label = f"{table_name}: {str(status).replace('_', ' ')}"
                metadata_rows.append((label, count))
        else:
            metadata_rows.append((str(table_name), counts))
    next_summary_row = _write_label_value_rows(ws, start_row=3, rows=metadata_rows, styles=styles) + 2

    # ------------------------------------------------------------------
    # 2. Output tables: explicit sheet routing retains every report table.
    # ------------------------------------------------------------------
    grouped_tables: dict[str, list[Any]] = {}
    for table in result.tables:
        sheet_name = getattr(table, "worksheet_name", None) or TABLE_WORKSHEETS.get(
            str(table.name), SHEET_INVENTORY
        )
        grouped_tables.setdefault(str(sheet_name), []).append(table)

    # Stable output-type order, preserving the prepared table order within each.
    group_order = tuple(SHEET_TAB_COLOURS)
    for sheet_name in sorted(grouped_tables, key=lambda name: group_order.index(_sheet_output_type(name))):
        tables = grouped_tables[sheet_name]
        if sheet_name == SHEET_REPORT_SUMMARY:
            ws = wb[SHEET_REPORT_SUMMARY]
            row_number = next_summary_row
        else:
            ws = wb.create_sheet(sheet_name)
            _style_sheet_defaults(ws)
            ws.cell(row=1, column=1, value=sheet_name).font = styles["sheet_font"]
            ws.row_dimensions[1].height = 21
            row_number = 3
        sheet_styles = _styles_for_sheet(ws, styles)
        for table in tables:
            row_number = _write_report_table_section(
                ws, start_row=row_number, report_table=table, styles=sheet_styles,
            )

    for ws in wb.worksheets:
        ws.print_area = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"
        # Detailed numeric tables remain wide for Excel analysis. Print them
        # over horizontal pages at normal size instead of shrinking 18-20
        # columns into one unreadable page; repeat their identifying labels.
        if ws.max_column > 16:
            ws.sheet_properties.pageSetUpPr.fitToPage = False
            ws.page_setup.scale = 100
            if ws.freeze_panes:
                from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
                column, _ = coordinate_from_string(ws.freeze_panes)
                last_label = column_index_from_string(column) - 1
                if last_label > 0:
                    ws.print_title_cols = f"A:{get_column_letter(last_label)}"
    wb.active = 0
    wb.save(workbook_path)
    return workbook_path
