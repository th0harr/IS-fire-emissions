"""Arrange prepared dwelling-emission results in the existing report contract.

This presentation adapter receives a validated model snapshot. It neither reads
survey responses nor calculates emission factors, PMFs, or aggregate quartiles.
Central-scenario item distributions and scenario sensitivity occupy distinct
tables and figures, preserving the inventory report's statistical conventions.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from scripts.fire.inventory_report_outputs import (
    BASE_LABELS, CATEGORY_LABELS, IDENTITY_COLUMNS, PROVENANCE_FIELDS,
    SAMPLE_LABELS, SCOPE_LABELS, TOTAL_NOTE, _detail_labels, _display_groups,
    _metric_columns, _sample_rows, _stored_row, _summary_plot, _wide_labels,
)
from scripts.inventory.dwelling_outputs import SAMPLE_FIELDS, SCOPES


SCENARIOS = ("lower", "central", "upper")
ORIGINS = (("total", "Total"), ("fossil", "Fossil"), ("biog", "Biogenic"))
EMISSION_UNIT = "kg CO2"
PRESENCE_NOTE = (
    "Central-scenario means and unconditional quartiles include valid zero item "
    "quantities. If-present statistics condition on item quantity > 0. Conditional "
    "quartiles describe item variation under fixed central emission parameters; "
    "they are not uncertainty bounds on the unconditional mean."
)
SCENARIO_NOTE = (
    "Lower, central and upper are emission-parameter sensitivity scenarios. "
    "They are not quartiles, confidence intervals or probable bounds for IS fires. "
    "Scenario means retain valid item-absence zeros and the same independently "
    "eligible inventory populations."
)
MODEL_NOTE = (
    "CO2 emissions = PMF-derived carbon stock × carbon-consumption fraction × "
    "fraction of released carbon allocated to CO2 × 44/12. Char factor is "
    "set to 1.0, so has no impact on current model. All inventory and "
    "emission statistics are per representative dwelling; only the optional "
    "event table scales results by the stated number of affected dwellings. "
    "CO is not estimated. Fossil and biogenic CO2 are reported separately; "
    "total CO2 is their physical mass sum, not CO2-equivalent."
)
PARAMETER_FIELDS = (
    "scenario", "scenario_label", 
    "combustion_completeness_factor", "char_formation_factor",
    "CO2_emission_factor", "effective_CO2_carbon_fraction", "co2_kg_per_kgC",
    "CO_status", "uncertainty_type", "combustion_completeness_basis",
    "CO2_emission_factor_basis", "citation_key", "notes",
)
PARAMETER_LABELS = {
    "scenario": "Scenario code", "scenario_label": "Sensitivity scenario",
    "combustion_completeness_factor": "Carbon consumed / initial inventory carbon",
    "char_formation_factor": "Char-formation factor (1 = neutral)",
    "CO2_emission_factor": "CO2-C / released carbon",
    "effective_CO2_carbon_fraction": "CO2-C / initial inventory carbon",
    "co2_kg_per_kgC": "CO2 per initial inventory carbon (kg CO2/kgC)",
    "CO_status": "CO estimate status", "uncertainty_type": "Scenario interpretation",
    "combustion_completeness_basis": "Carbon-consumption basis",
    "CO2_emission_factor_basis": "CO2-allocation basis",
    "citation_key": "Citation key",
    "notes": "Model assumptions and notes",
}


def _metrics() -> list[dict]:
    return [{
        "key": part, "title": f"{label} CO2 emissions (central)",
        "unit": EMISSION_UNIT, "name_prefix": f"emissions_{part}_central",
        "mean": f"expected_{part}_CO2_kg",
        "conditional_mean": f"mean_{part}_CO2_if_present_kg",
        **{stat: f"{stat}_{part}_CO2_if_present_kg" for stat in ("q25", "median", "q75")},
        **{f"unconditional_{stat}": f"{stat}_{part}_CO2_kg"
           for stat in ("q25", "median", "q75")},
        "footer": (
            "Central emission parameters held fixed. n = eligible dwellings; "
            "n+ = dwellings with positive item quantity.\n"
            "Conditional quartiles show item variation, not emission-parameter "
            "uncertainty. Present items can contribute zero CO2."
        ),
    } for part, label in ORIGINS]


def _display_value(value: Any) -> Any:
    """Keep scalar metadata intact and make structured provenance readable."""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return value


def _enrich(row: dict, settlement_labels: dict) -> dict:
    copied = dict(row)
    group = copied.get("settlement_code")
    copied.setdefault("settlement_label", "All settlements" if group is None
                      else settlement_labels.get(group, str(group)))
    if "item_category" in copied:
        copied.setdefault("category_label", CATEGORY_LABELS[copied["item_category"]])
        copied.setdefault("item_label", copied["item_name"].replace("_", " ").capitalize())
    if "inventory_scope" in copied:
        copied.setdefault("scope_label", SCOPE_LABELS[copied["inventory_scope"]])
    copied.setdefault("scenario_label", str(copied["scenario"]).capitalize())
    return copied


def _scenario_plot(scope_index: dict, labels: dict) -> dict:
    rows = []
    for group, _ in _display_groups(labels):
        rows.append({
            "settlement_code": group,
            "label": "All settlements (pooled)" if group is None else labels[group],
            **{f"{scenario}_value": scope_index[scenario, group, "whole_dwelling"]
               ["expected_total_CO2_kg"] for scenario in SCENARIOS},
        })
    return {
        "kind": "emission_scenarios", "output_type": "emissions", "folder": "emissions",
        "name": "emissions_scenarios_by_settlement",
        "title": "CO2 emissions: sensitivity scenarios by settlement",
        "unit": EMISSION_UNIT, "rows": rows,
        "series": [{"column": f"{scenario}_value", "label": scenario.capitalize(),
                    "scenario": scenario} for scenario in SCENARIOS],
        "note": SCENARIO_NOTE,
    }


def _pooled_inventory_comparison_plot(scope_index: dict) -> dict:
    """Arrange the four stored pooled means without averaging settlements.

    Category populations remain independent. The whole-dwelling result is the
    model's stored sum of category means, not an aggregate of item quartiles.
    """
    labels = {
        "item_fixed": "Fixed combustibles",
        "item_movable": "Movable items",
        "item_fuel": "Stored fuels",
        "whole_dwelling": "Total",
    }
    fields = (
        "expected_biog_CO2_kg", "expected_fossil_CO2_kg", "expected_total_CO2_kg",
        *SAMPLE_FIELDS.values(), "result_status",
    )
    return {
        "kind": "emission_inventory_comparison", "output_type": "emissions",
        "folder": "emissions", "name": "emissions_pooled_by_inventory_type",
        "title": "CO2 emissions by inventory type",
        "subtitle": "All settlements pooled · central scenario",
        "unit": EMISSION_UNIT,
        "rows": [{
            "inventory_scope": scope, "label": labels[scope],
            **{field: scope_index[None, scope].get(field) for field in fields},
        } for scope in SCOPES],
        "segments": [
            {"column": "expected_biog_CO2_kg", "label": "Biogenic CO2",
             "palette": "emissions_biogenic"},
            {"column": "expected_fossil_CO2_kg", "label": "Fossil CO2",
             "palette": "emissions_fossil"},
        ],
        "total_column": "expected_total_CO2_kg",
        "note": (
            "Means include valid absence zeros; each category uses its own eligible population.\n"
            "Total = fixed + movable + stored-fuel means. Total-row n is fixed / movable / fuel.\n"
            "Pooled PMFs provide the estimates; no aggregate quartiles are inferred."
        ),
    }


def build_emission_report_tables(emission_result: dict, table_class: Callable) -> tuple[list, dict]:
    """Return report tables and metadata from a validated emissions snapshot.

    The model supplies all numeric outputs, including scenario-specific values
    and event scaling. The joins below only choose and arrange those outputs.
    """
    labels = dict(emission_result["settlement_labels"])
    details = [_enrich(row, labels) for row in emission_result["item_rows"]]
    aggregate_rows = [_enrich(row, labels) for row in emission_result["scope_rows"]]
    if not details or not aggregate_rows:
        raise ValueError("Emissions report requires populated item and dwelling outputs.")
    by_item = {(r["scenario"], r["settlement_code"], r["item_name"]): r for r in details}
    by_scope = {(r["scenario"], r["settlement_code"], r["inventory_scope"]): r
                for r in aggregate_rows}
    if len(by_item) != len(details) or len(by_scope) != len(aggregate_rows):
        raise ValueError("Emissions report received duplicated scenario/item or scenario/scope rows.")
    for group, _ in _display_groups(labels):
        for scenario in SCENARIOS:
            for scope in SCOPES:
                if (scenario, group, scope) not in by_scope:
                    raise ValueError(f"Missing emissions scope: {scenario}/{group!r}/{scope}.")
    metrics = _metrics()
    central = [row for row in details if row["scenario"] == "central"]
    pooled = [row for row in central if row["settlement_code"] is None]
    if not pooled:
        raise ValueError("Emissions report requires pooled central-scenario item rows.")
    central_scopes = {(group, scope): row for (scenario, group, scope), row in by_scope.items()
                      if scenario == "central"}
    columns_by_group = ["pooled", *labels]

    # The summary retains three separate eligibility rows, as in the carbon report.
    summary_rows = _sample_rows(central_scopes, labels, list(SAMPLE_FIELDS.values()))
    for metric in metrics:
        for scope in SCOPES:
            summary_rows.append(_stored_row(
                f"{scope}_{metric['key']}",
                f"{SCOPE_LABELS[scope]}: {metric['key'] if metric['key'] != 'biog' else 'biogenic'} CO2",
                EMISSION_UNIT, central_scopes, labels, scope, metric["mean"],
            ))
    stacked = _summary_plot(
        central_scopes, labels, output_type="emissions", folder="emissions",
        name="emissions_central_by_settlement", title="CO2 emissions by settlement — central scenario",
        unit=EMISSION_UNIT, field="expected_total_CO2_kg",
    )
    stacked["value_label"] = "Expected CO2 emissions per dwelling — central scenario"
    stacked["note"] = (
        "Central emission parameters held fixed; means include valid absence zeros.\n"
        "n shows separate fixed, movable and stored-fuel populations. Pooled inputs "
        "are a separate survey summary."
    )
    stacked["additional_plots"] = [_pooled_inventory_comparison_plot(central_scopes)]
    tables = [table_class(
        stage="emissions", name="emissions_scope_summary", worksheet_name="emissions_summary",
        title="CO2 emissions by settlement — central scenario", output_type="emissions",
        rows=summary_rows, columns=["statistic_label", "unit", *columns_by_group],
        column_labels=_wide_labels(labels), applied_groupings=["settlement"],
        description="Expected CO2 contributions per representative dwelling under central parameters.",
        summary_lines=[TOTAL_NOTE, SCENARIO_NOTE], plot_settings=stacked,
    )]

    # Category sheets use one section per carbon origin, matching carbon-stock sheets.
    for category, category_label in CATEGORY_LABELS.items():
        category_items = [row for row in pooled if row["item_category"] == category]
        suffix = category.removeprefix("item_")
        for metric in metrics:
            rows = [{
                "_row_type": "sample_size", "item_label": "Eligible sample size (n)", "unit": "",
                **{column: central_scopes[group, "whole_dwelling"][SAMPLE_FIELDS[category]]
                   for group, column in _display_groups(labels)},
            }]
            comments = {}
            for item in category_items:
                row = {"item_label": item["item_label"], "unit": EMISSION_UNIT}
                for group, column in _display_groups(labels):
                    source = by_item["central", group, item["item_name"]]
                    row[column] = source[metric["mean"]]
                    comments[len(rows), column] = (
                        f"Central scenario\nItem: {item['item_name']}\n"
                        f"Eligible item observations: {source['n_observations']}\n"
                        f"Present observations: {source['n_present']}\n"
                        f"Result status: {source.get('result_status', '')}\n{source.get('notes') or ''}"
                    )
                rows.append(row)
            tables.append(table_class(
                stage="emissions", name=f"emissions_{suffix}_{metric['key']}_mean",
                worksheet_name=f"emissions_{suffix}", output_type="emissions",
                title=f"{category_label}: {metric['title']}", rows=rows,
                columns=["item_label", "unit", *columns_by_group],
                column_labels=_wide_labels(labels, item=True), applied_groupings=["settlement"],
                description="Mean CO2 per eligible dwelling, including valid item-absence zeros.",
                summary_lines=["The n row gives category eligibility; item-specific counts are in cell comments and the detail sheets."],
                cell_notes=comments,
            ))

    # Join the scenario means onto central item statistics; never mix scenario
    # endpoints with conditional item quartiles or present them as error bars.
    detail_labels = _detail_labels(metrics)
    detail_labels.update({
        "build_id": "Source carbon build ID",
        "created_at_utc": "Source carbon build time (UTC)",
        "input_signature": "Source carbon input signature",
    })
    sensitivity_fields = []
    for part, origin in ORIGINS:
        for scenario in ("lower", "upper"):
            field = f"{scenario}_expected_{part}_CO2_kg"
            sensitivity_fields.append(field)
            detail_labels[field] = f"{origin} CO2: {scenario} sensitivity mean ({EMISSION_UNIT})"
    central_with_scenarios = []
    for source in central:
        copied = dict(source)
        for part, _ in ORIGINS:
            for scenario in ("lower", "upper"):
                copied[f"{scenario}_expected_{part}_CO2_kg"] = by_item[
                    scenario, source["settlement_code"], source["item_name"]
                ][f"expected_{part}_CO2_kg"]
        central_with_scenarios.append(copied)
    detail_columns = [*IDENTITY_COLUMNS,
                      *[field for metric in metrics for field in _metric_columns(metric)],
                      *sensitivity_fields, "result_status", "notes", *PROVENANCE_FIELDS]
    for worksheet, title, rows, extras in (
        ("emissions_pooled", "Pooled CO2 item statistics — central scenario",
         [r for r in central_with_scenarios if r["settlement_code"] is None], []),
        ("emissions_all_stats", "CO2 item statistics by settlement — central scenario",
         central_with_scenarios, ["settlement_label", "settlement_code"]),
    ):
        tables.append(table_class(
            stage="emissions", name="emissions_item_summary" if not extras else "emissions_item_statistics",
            worksheet_name=worksheet, title=title, output_type="emissions", rows=rows,
            columns=[*extras, *detail_columns], column_labels=detail_labels, filterable=True,
            applied_groupings=["settlement"] if extras else [], description=PRESENCE_NOTE,
            summary_lines=[SCENARIO_NOTE, "Blank values remain undefined; genuine zero contributions remain numeric zero. Pooled rows are not additional settlement observations."],
            plot_settings={
                "kind": "emission_item_distribution", "output_type": "emissions", "folder": "emissions",
                "total_metric": metrics[0],
                "origin_metrics": [
                    {**metrics[2], "label": "Biogenic", "palette": "emissions_biogenic"},
                    {**metrics[1], "label": "Fossil", "palette": "emissions_fossil"},
                ],
                "origin_name_prefix": "emissions_origins_central",
            } if not extras else {},
        ))

    ordered_scopes = [by_scope[scenario, group, scope]
                      for group, _ in _display_groups(labels)
                      for scope in SCOPES for scenario in SCENARIOS]
    scope_columns = ["settlement_label", "settlement_code", "scope_label", "scenario_label",
                     "n_fixed", "n_movable", "n_fuel"]
    result_fields = [f"expected_{part}_CO2_kg" for part, _ in ORIGINS]
    scope_labels = {**BASE_LABELS, **PARAMETER_LABELS, **SAMPLE_LABELS,
                    "scope_label": "Inventory scope",
                    **{f"expected_{part}_CO2_kg": f"{origin} CO2 per dwelling ({EMISSION_UNIT})"
                       for part, origin in ORIGINS}}
    tables.append(table_class(
        stage="emissions", name="emissions_scenarios", worksheet_name="emissions_scenarios",
        title="CO2 sensitivity scenarios by settlement and inventory scope", output_type="emissions",
        rows=ordered_scopes, columns=[*scope_columns, *result_fields,
                                     "combustion_completeness_factor", "char_formation_factor",
                                     "CO2_emission_factor", "co2_kg_per_kgC", "result_status"],
        column_labels=scope_labels, filterable=True, applied_groupings=["settlement"],
        description=SCENARIO_NOTE, summary_lines=[TOTAL_NOTE],
        plot_settings=_scenario_plot(by_scope, labels),
    ))

    records = [{key: _display_value(record.get(key)) for key in PARAMETER_FIELDS}
               for record in emission_result["scenario_records"]]
    tables.append(table_class(
        stage="emissions", name="emissions_parameters", worksheet_name="emissions_parameters",
        title="Emission parameters and source assumptions", output_type="emissions", rows=records,
        columns=list(PARAMETER_FIELDS), column_labels=PARAMETER_LABELS,
        description=MODEL_NOTE, summary_lines=[
            SCENARIO_NOTE,
            "Citation keys identify references in the inventory database's literature_sources table.",
        ],
    ))
    metadata = dict(emission_result.get("metadata", {}))
    metadata_labels = {"build_id": "Emission build ID", "created_at_utc": "Emission build time (UTC)",
                       "input_signature": "Emission input signature", "source_build_id": "Source carbon build ID"}
    method_rows = [{"parameter_label": metadata_labels.get(key, str(key).replace("_", " ").capitalize()),
                    "parameter_value": _display_value(value)} for key, value in metadata.items()]
    method_rows.insert(0, {"parameter_label": "Affected dwellings for optional event scaling",
                           "parameter_value": emission_result.get("affected_dwellings", 1)})
    tables.append(table_class(
        stage="emissions", name="emissions_provenance", worksheet_name="emissions_provenance",
        title="Emission method and provenance", output_type="emissions", rows=method_rows,
        columns=["parameter_label", "parameter_value"],
        column_labels={"parameter_label": "Parameter / provenance", "parameter_value": "Value"},
        summary_lines=[MODEL_NOTE],
    ))

    affected = emission_result.get("affected_dwellings", 1)
    if affected > 1:
        event_fields = [f"event_{part}_CO2_kg" for part, _ in ORIGINS]
        event_rows = [{**row, "affected_dwellings": affected} for row in ordered_scopes]
        tables.append(table_class(
            stage="emissions", name="emissions_event", worksheet_name="emissions_event",
            title=f"Illustrative event CO2 emissions: {affected:g} affected dwellings",
            output_type="emissions", rows=event_rows,
            columns=[*scope_columns, "affected_dwellings", *event_fields, "result_status"],
            column_labels={**scope_labels, "affected_dwellings": "Affected dwellings (scenario input)",
                           **{field: f"{origin} CO2 for specified event ({EMISSION_UNIT})"
                              for field, (_, origin) in zip(event_fields, ORIGINS)}},
            filterable=True, applied_groupings=["settlement"],
            description="Each settlement row is a separate illustrative event using its representative dwelling. These rows must not be added across settlements or to the pooled row.",
            summary_lines=[SCENARIO_NOTE, "No event frequency or annual emissions are inferred. Sample counts describe inventory evidence, not numbers of observed fire events."],
        ))
    metadata.update({"emissions_note": MODEL_NOTE, "emissions_presence_note": PRESENCE_NOTE,
                     "emissions_scenario_note": SCENARIO_NOTE,
                     "emissions_affected_dwellings": affected})
    return tables, metadata
