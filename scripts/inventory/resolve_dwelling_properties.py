# scripts/inventory/resolve_dwelling_properties.py
"""Resolve staged dwelling observations into model-facing inventory quantities.

The Excel workbooks define adjustable geometry assumptions, proxy selections,
warning messages and inclusion policies. The calculations and detection of
problematic observations are handled here. No survey quantities are invented.
Carbon stocks are calculated separately from these resolved quantities.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
import math
from pathlib import Path
import sqlite3
from uuid import uuid4

from scripts.db_lock import acquire_lock, release_lock
from scripts.ingest_utils import active_source, db_connect, insert_rows
from scripts.inventory.init_IS_inventory_db import SCHEMA_VERSION
from scripts.inventory.dwelling_resolution import invalidate_dwelling_results


# -----------------------------------------------------------------------------
# Code-based mappings and calculation conventions
# -----------------------------------------------------------------------------

STAGE = 'dwelling_resolution'
FIXED = 'item_fixed'
MOVABLE = 'item_movable'
FUEL = 'item_fuel'
ELIGIBILITY_FIELDS = {FIXED: 'eligible_fixed', MOVABLE: 'eligible_movable', FUEL: 'eligible_fuel'}

# Each of these survey fields already uses the canonical item vocabulary.
# Only the corresponding geometry needs to be calculated (no extra mapping).
FIXED_COVERINGS = {
    'wall_ext_cladding_item_name': 'wall_ext_cladding',
    'wall_int_cladding_item_name': 'wall_int_cladding',
    'floor_covering_item_name': 'floor_covering',
    'roof_covering_item_name': 'roof_covering',
}
# Geometry rule and optional material-proxy rule for each covering role.
COVERING_RULES = {
    'wall_ext_cladding': ('I05', 'G04'),
    'wall_int_cladding': ('I06', 'G05'),
    'floor_covering': (None, 'G03'),
    'roof_covering': (None, 'G03'),
}
FRAME_FIELDS = {
    'wall_ext_frame': ('wall_ext_frame_item_name', 'G04'),
    'roof_frame': ('roof_frame_item_name', 'G03'),
}
MOVABLE_TYPES = ('mattress', 'wardrobe', 'cupboard', 'sofa', 'table',
                 'chair', 'sideboard', 'cooker', 'bed_frame')
SINGLE_VARIANT_ITEMS = {
    'fridge_freezer_count': 'fridge_freezer',
    'tv_computer_count': 'tv_computer',
    'other_electrical_count': 'other_electrical',
}
MOVABLE_COUNT_FIELDS = tuple(f'{name}_count' for name in MOVABLE_TYPES) + tuple(SINGLE_VARIANT_ITEMS)
WOODEN_FRAME_ITEM = 'frame_wood'
ROOF_TYRE_ITEM = 'roof_tyre'
BOOLEAN_VALUES = {'yes': 1, 'no': 0, None: None}

# May's recorded internal wall area includes both faces of a partition.
# This is a source-data convention, not an adjustable geometry parameter.
# The independently adjustable internal_wall_faces parameter controls only
# the number of physical covering sheets included in our material inventory.
RECORDED_INTERNAL_WALL_FACES = 2

# Original geometry conventions used by May (2026), Fig. 4.
# Map the internal wall area ratio to the possible partition counts.
MAY_DWELLING_HEIGHT_M = 2.4

# May's assumed layouts for 3 and 4 partitions give the same internal wall area.
# We therefore cannot distinguish between these two cases from the recorded areas.
# To retain this uncertainty, we record the lower and upper possible partition
# counts, with 3- and 4-partition dwellings grouped together.
PARTITION_COUNT_MAPPING = {
    2: (1, 1),
    3: (2, 2),
    4: (3, 4),
    5: (5, 5),
    6: (6, 6),
}

ENERGY_USES = ('cooking', 'heating', 'lighting', 'other')
# F04a: restrict inferred shared sources to cooking/heating and the two
# plausible liquid/gaseous fuels agreed during the input review. Other energy
# uses still participate in reconciliation when their fuel is explicitly known.
SHARED_SOURCE_USES = ('cooking', 'heating')
SHARED_SOURCE_ITEMS = {'fuel_gas', 'fuel_paraffin'}

# F09 diagnostic thresholds (inclusive). Apply to individual reported values,
# not the consolidated stock. These values never correct/cap a quantity.
# Threshold justifications and citations are recorded in F09.
HIGH_FUEL_QUANTITIES = {'fuel_gas': 100.0, 'fuel_paraffin': 20.0, 'fuel_candle': 30.0}

# CLI overrides only relax the corresponding optional whole-model exclusion.
# They do not change a quantity, remove a warning or make an incomplete
# category eligible for statistical modelling.
AREA_OVERRIDE_RULES = {'G03'}
ITEM_OVERRIDE_RULES = {'I03'}

# Rule conditions are detected explicitly below, rather than interpreting
# free-text data_issue/notes as executable expressions. Check that the staged
# method is one that this implementation actually performs. A new method
# requires a corresponding calculation function, rather than silently using
# the old calculation with a new label. Proxy targets, exclusion flags and
# warning definitions are read from the database at run time.
IMPLEMENTED_METHODS = {
    'G03': 'zero_contribution', 'G04': 'zero_contribution', 'G05': 'zero_contribution',
    'I03': 'zero_contribution', 'I04': 'modal_proxy', 'I05': 'modal_proxy',
    'I06': 'modal_proxy', 'I08': 'no_proxy', 'I13': 'zero_contribution',
    'I14': 'retain_zero_count', 'F01': 'map_energy_source',
    'F04a': 'infer_shared_fuel_source', 'F04b': 'retain_unresolved',
    'F05': 'zero_contribution', 'F06': 'retain_zero_quantity',
    'F07': 'sum_distinct_fuel_quantities', 'F08a': 'zero_contribution',
    'F08b': 'retain_reported_quantities', 'F09': 'retain_reported_quantity',
}

# Fallback warning for a future input that cannot be resolved by the current
# rules. Do not substitute a quantity or material without supporting evidence.
# It is inserted only when needed (as for resolve_item_properties.py).
FALLBACK_WARNING = 'dwelling_inventory_unresolved'
FALLBACK_DEFINITION = {
    'warning_code': FALLBACK_WARNING, 'warning_category': 'inventory',
    'warning_severity': 'warning',
    'warning_description': 'Inventory contribution unresolved: no unsupported proxy assigned; category excluded from statistical estimates.',
}


# -----------------------------------------------------------------------------
# Load staged inputs and rule definitions
# -----------------------------------------------------------------------------

@dataclass
class ModelInputs:
    observations: list[dict]
    rules: dict[str, dict]
    parameters: dict[str, float]
    energy_mapping: dict[str, dict]
    stocks: dict[str, dict]
    warnings: dict[str, dict]
    modal_items: dict[str, str]
    resolution_source_id: str
    run_id: str
    overrides: set[str]
    include_all: bool


def rows_by_key(con, table, key):
    return {r[key]: dict(r) for r in con.execute(f'SELECT * FROM {table}')}


def get_modal_items(observations: list[dict]) -> dict[str, str]:
    """I04: determine the most common identified variant for each item type.

    Count dwellings reporting a positive quantity, not the sum of their item
    counts. Unknown/other compositions are not identified material proxies.
    A tie or lack of evidence is not a defensible unique modal substitution.
    """
    modal = {}
    for role in MOVABLE_TYPES:
        counts = Counter(r[f'{role}_item_name'] for r in observations
                         if (r[f'{role}_count'] or 0) > 0
                         and r[f'{role}_item_name'] is not None
                         and not r[f'{role}_item_name'].endswith(('_unknown', '_other')))
        ranked = counts.most_common(2)
        if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]):
            modal[role] = ranked[0][0]
    return modal


def load_model_inputs(con, *, run_id, overrides, include_all) -> ModelInputs:
    con.row_factory = sqlite3.Row
    if con.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION:
        raise ValueError(f'Expected schema v{SCHEMA_VERSION}; run init_IS_inventory_db first.')
    survey_source = active_source(con, 'survey')
    rule_source = active_source(con, 'dwelling_resolution')
    if not survey_source or not rule_source:
        raise ValueError('Ingest the dwelling survey and dwelling resolution rules first.')
    observations = [dict(r) for r in con.execute(
        'SELECT * FROM dwelling_observations WHERE source_id=? ORDER BY dwelling_id', (survey_source,))]
    if not observations:
        raise ValueError('No staged dwelling observations available.')

    # Ensure all item properties have been built for the current vocabulary.
    # Changed upstream inputs invalidate these tables, so coverage is enough
    # to prevent a build using missing/stale item stocks.
    stocks = rows_by_key(con, 'item_carbon_stock', 'item_name')
    expected_items = {r[0] for r in con.execute('SELECT item_name FROM item_dictionary')}
    if not stocks or set(stocks) != expected_items:
        raise ValueError('Run resolve_items --apply before resolve_dwellings.')

    # Join each rule to its specific details, keeping the common information
    # (warning, exclusion policy, citation etc.) in the parent table.
    rules = rows_by_key(con, 'dwelling_resolution_rules', 'rule_id')
    for table in ('dwelling_geometry_rules', 'dwelling_inventory_rules', 'dwelling_fuel_rules'):
        for r in con.execute(f'SELECT * FROM {table}'):
            rules[r['rule_id']].update(dict(r))
    for rule_id, method in IMPLEMENTED_METHODS.items():
        if rule_id not in rules or rules[rule_id]['resolution_method'] != method:
            raise ValueError(f'{rule_id}: expected implemented method {method!r}. Check dwelling rules.')
    # Do not silently ignore new rules with no implemented detector.
    if set(rules) - set(IMPLEMENTED_METHODS):
        raise ValueError(f'Unimplemented dwelling rules: {sorted(set(rules) - set(IMPLEMENTED_METHODS))}')

    params = dict(con.execute('SELECT parameter_name, value FROM geometry_parameters'))
    # Minimal numerical safeguards: avoid division by zero or invalid areas.
    for key in ('framing_spacing', 'roof_floor_area_ratio', 'internal_wall_faces'):
        if params[key] <= 0:
            raise ValueError(f'{key} must be positive.')
    if params['framing_additional_fraction'] < 0:
        raise ValueError('framing_additional_fraction cannot be negative.')
    for key in ('external_opening_fraction', 'internal_opening_fraction'):
        if not 0 <= params[key] <= 1:
            raise ValueError(f'{key} must lie between 0 and 1.')
    # Height and storey count remain documented assumptions. Areas are already
    # supplied by the survey, so multiplying by height or storeys again would
    # incorrectly increase these quantities. No partition-count estimation.

    return ModelInputs(observations, rules, params,
                       rows_by_key(con, 'energy_source_mapping', 'energy_source'),
                       stocks, rows_by_key(con, 'warning_definitions', 'warning_code'),
                       get_modal_items(observations), rule_source, run_id,
                       overrides, include_all)


# -----------------------------------------------------------------------------
# Preparing resolved rows, assigning rules and recording warnings
# -----------------------------------------------------------------------------


def join_notes(*parts):
    return ' | '.join(dict.fromkeys(str(p) for p in parts if p)) or None


def add_code(row, code):
    codes = (row['warning_codes'] or '').split(';') if row['warning_codes'] else []
    row['warning_codes'] = ';'.join(dict.fromkeys([*codes, code]))


@dataclass
class PreparedDwelling:
    raw: dict
    inputs: ModelInputs
    next_inventory_id: int
    dwelling: dict = field(init=False)
    inventory: list[dict] = field(default_factory=list)
    assignments: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)

    def __post_init__(self):
        r = self.raw
        self.dwelling = dict(
            dwelling_id=r['dwelling_id'], case_id=r['case_id'], settlement_code=r['settlement_code'],
            area_floor_m2=r['area_floor_m2'] or 0.0,
            wall_ext_area_m2=r['wall_ext_area_m2'] or 0.0,
            wall_int_area_m2=r['wall_int_area_m2'] or 0.0,
            roof_area_m2=(r['area_floor_m2'] or 0.0) * self.inputs.parameters['roof_floor_area_ratio'],
            wall_int_wooden_frame=BOOLEAN_VALUES[r['wall_int_wooden_frame']],
            tyres_on_roof=BOOLEAN_VALUES[r['tyres_on_roof']],
            eligible_fixed=1, eligible_movable=1, eligible_fuel=1,
            omit_from_model_default=0, omit_from_model=0, warning_codes=None,
            resolution_source_id=self.inputs.resolution_source_id, run_id=self.inputs.run_id,
        )

    def exclude_category(self, category):
        self.dwelling[ELIGIBILITY_FIELDS[category]] = 0

    def add_inventory(self, category, role, item, quantity, unit, *, method='direct', uses=None, notes=None):
        # One authoritative quantity, in the same reference unit as the item
        # stock. NULL item names are permitted for absent/unresolved items.
        # Never treat an unknown unit as a known mass or volume.
        if item is not None:
            stock = self.inputs.stocks[item]
            if stock['type'] != category or (unit is not None and stock['reference_unit'] != unit):
                raise ValueError(f'{self.raw["case_id"]}: {item} incompatible with {category}/{unit}')
            unit = stock['reference_unit']
        row = dict(inventory_id=self.next_inventory_id, dwelling_id=self.raw['dwelling_id'],
                   item_name=item, item_category=category, inventory_role=role, quantity=quantity,
                   reference_unit=unit, energy_uses=';'.join(uses) if uses else None,
                   resolution_method=method, rule_id=None, resolution_notes=notes,
                   warning_codes=None, omit_from_model_default=0, omit_from_model=0)
        self.next_inventory_id += 1
        self.inventory.append(row)
        return row

    def warn(self, code, notes, row=None):
        if not code:
            return
        definition = self.inputs.warnings.get(code)
        if code == FALLBACK_WARNING and definition is None:
            definition = FALLBACK_DEFINITION
        if definition is None:
            raise ValueError(f'Undefined warning code: {code}')
        add_code(self.dwelling, code)
        if row is not None:
            add_code(row, code)
        self.warnings.append(dict(
            run_id=self.inputs.run_id, stage=STAGE, dwelling_id=self.raw['dwelling_id'],
            case_id=self.raw['case_id'], source_id=self.raw['source_id'], source_row=self.raw['source_row'],
            item_name=row['item_name'] if row else None,
            warning_code=code, warning_category=definition['warning_category'],
            warning_severity=definition['warning_severity'], warning_description=definition['warning_description'],
            resolution=notes,
        ))

    def apply_rule(self, rule_id, row=None, *, notes=None, principal=False, emit_warning=True):
        """Record every triggered rule, including the non-corrective warnings.

        The parent rule defines the inclusion policy. A rule can exclude a
        dwelling or an item contribution, but never removes it from the pool
        of resolved records. Category eligibility is assessed separately.
        """
        rule = self.inputs.rules[rule_id]
        detail = join_notes(notes, rule['notes'])
        if row is not None:
            if principal or row['rule_id'] is None:
                row['rule_id'] = rule_id
                row['resolution_method'] = rule['resolution_method']
            row['resolution_notes'] = join_notes(row['resolution_notes'], notes)
            if rule['warning_code'] and (emit_warning or rule['rule_category'] == 'geometry'):
                add_code(row, rule['warning_code'])
        if rule['exclude_from_category_statistics']:
            self.exclude_category(rule['item_category'])
        overridden = self.inputs.include_all or rule_id in self.inputs.overrides
        if rule['exclude_from_model_default']:
            target = self.dwelling if rule['exclusion_scope'] == 'dwelling' else row
            if target is None:
                raise ValueError(f'{rule_id}: item exclusion requires an inventory contribution.')
            target['omit_from_model_default'] = 1
            if not overridden:
                target['omit_from_model'] = 1
            detail = join_notes(detail, 'Default exclusion overridden for this run.' if overridden
                                else 'Excluded from current model output.')
        self.assignments.append(dict(dwelling_id=self.raw['dwelling_id'],
                                     inventory_id=row['inventory_id'] if row else None,
                                     rule_id=rule_id, resolution_notes=detail))
        if emit_warning:
            self.warn(rule['warning_code'], join_notes(f'Rule {rule_id}', detail), row)

    def unresolved(self, row, notes):
        self.exclude_category(row['item_category'])
        row['resolution_notes'] = join_notes(row['resolution_notes'], notes)
        self.warn(FALLBACK_WARNING, notes, row)

    def finish(self):
        # Whole-dwelling exclusions propagate to contribution flags for simple
        # queries of the default result. This does NOT change category eligibility.
        # Valid movable data from zero-floor-area dwellings (and vice versa)
        # therefore remain available for category-specific PMFs.
        for row in self.inventory:
            for flag in ('omit_from_model_default', 'omit_from_model'):
                row[flag] = max(row[flag], self.dwelling[flag])
            if row['item_name'] is not None and (row['quantity'] or 0) > 0:
                stock = self.inputs.stocks[row['item_name']]
                if any(stock[k] is None for k in ('carbon_total_kg', 'carbon_fossil_kg', 'carbon_biog_kg')):
                    self.unresolved(row, 'Positive quantity has unresolved item carbon properties.')


# -----------------------------------------------------------------------------
# Geometry and fixed combustible inventory
# -----------------------------------------------------------------------------

def infer_partition_count(r: dict) -> tuple[int | None, int | None]:
    """Infer the possible partition counts from recorded geometry."""

    floor_area = r['area_floor_m2']
    internal_area = r['wall_int_area_m2']

    # Insufficient geometry to infer partition count.
    if floor_area is None or floor_area <= 0 or internal_area is None:
        return None, None

    # Accept zero partitions where no covering or wooden frame is reported.
    if internal_area == 0:
        if (
            r['wall_int_cladding_item_name'] is None
            and r['wall_int_wooden_frame'] == 'no'
        ):
            return 0, 0

        return None, None

    # Reverse May's internal wall area calculation.
    ratio = internal_area / (
        MAY_DWELLING_HEIGHT_M * math.sqrt(floor_area)
    )

    # Identify the corresponding partition arrangement.
    # Allow for floating-point precision differences.
    for expected_ratio, counts in PARTITION_COUNT_MAPPING.items():
        if math.isclose(
            ratio, expected_ratio, rel_tol=0.0, abs_tol=1e-6
        ):
            return counts

    # No recognised partition arrangement.
    return None, None



def resolve_geometry(p: PreparedDwelling) -> set[str]:
    """Resolve the recorded areas and identify genuinely incomplete geometry."""
    r = p.raw
    missing = set()
    if not r['area_floor_m2']:
        missing.add('G03')
        p.apply_rule('G03', notes='Floor and roof area-dependent quantities set to zero.')
    if not r['wall_ext_area_m2']:
        missing.add('G04')
        p.apply_rule('G04', notes='External covering and framing quantities set to zero.')

    # Zero internal area is not automatically invalid: a dwelling can have no
    # partitions. A NULL area, missing main geometry, identified covering, or
    # reported wooden framing provides evidence that a zero may be unresolved.
    # We cannot recover zeros introduced by May's cleaning, so this is a
    # conservative eligibility convention rather than a reconstructed area.
    if r['wall_int_area_m2'] is None or (not r['wall_int_area_m2'] and (
            not r['area_floor_m2'] or not r['wall_ext_area_m2']
            or r['wall_int_cladding_item_name'] is not None
            or r['wall_int_wooden_frame'] == 'yes')):
        missing.add('G05')
        p.apply_rule('G05', notes='Internal covering and framing quantities set to zero; no area proxy.')

    # Infer partition count independently of the adjustable geometry parameters.
    (
        p.dwelling['partition_count_min'],
        p.dwelling['partition_count_max'],
    ) = infer_partition_count(r)

    return missing


def frame_length(area_m2: float, parameters: dict) -> float:
    """May's simplified framing calculation; area/spacing gives metres."""
    # Convert the modelled frame area to a length in metres.
    return area_m2 / parameters['framing_spacing'] * (1 + parameters['framing_additional_fraction'])


def resolve_fixed_inventory(p: PreparedDwelling, missing_geometry: set[str]) -> None:
    r, d, params = p.raw, p.dwelling, p.inputs.parameters

    # ------------------------------------------------------------------
    # Covering areas and framing lengths.
    # ------------------------------------------------------------------
    # Apply the opening corrections to the wall plane used for both
    # covering and framing calculations. Do not add a second wall material.
    ext = d['wall_ext_area_m2'] * (1 - params['external_opening_fraction'])
    partition = (d['wall_int_area_m2'] / RECORDED_INTERNAL_WALL_FACES
                 * (1 - params['internal_opening_fraction']))
    int_covering = partition * params['internal_wall_faces']
    roof = d['roof_area_m2']
    quantities = {'wall_ext_cladding': ext, 'wall_int_cladding': int_covering,
                  'floor_covering': d['area_floor_m2'], 'roof_covering': roof}

    for survey_field, role in FIXED_COVERINGS.items():
        item, q = r[survey_field], quantities[role]
        proxy_rule, geometry_rule = COVERING_RULES[role]
        # Only substitute missing covering where a positive area actually exists.
        # The proxy itself is read from the inventory rule, not hard-coded.
        applied_proxy = item is None and q > 0 and proxy_rule is not None
        if applied_proxy:
            item = p.inputs.rules[proxy_rule]['proxy_item_name']
        row = p.add_inventory(FIXED, role, item, q, 'm2', method='geometry_calculation')
        if geometry_rule in missing_geometry:
            p.apply_rule(geometry_rule, row, notes='No quantified area-dependent contribution.', emit_warning=False)
        if applied_proxy and item is not None:
            p.apply_rule(proxy_rule, row, notes=f'Covering proxy: {item}. Recorded framing unchanged.', principal=True)
            if proxy_rule == 'I06':
                p.warn('may_deviation', 'Internal covering proxy is our modelling assumption; no numerical comparison with May performed.', row)
        elif item is None and q > 0:
            p.unresolved(row, f'{survey_field}: no identified covering or usable proxy.')

    # External and roof framing: retain the reported frame material. Internal
    # frame length uses the PHYSICAL partition area, not both exposed faces.
    # Changing internal_wall_faces therefore cannot double-count the frame.
    frame_areas = {'wall_ext_frame': ext, 'roof_frame': roof}
    for role, (survey_field, geometry_rule) in FRAME_FIELDS.items():
        item = r[survey_field]
        length = frame_length(frame_areas[role], params)
        row = p.add_inventory(FIXED, role, item, length, 'm', method='geometry_calculation')
        if geometry_rule in missing_geometry:
            p.apply_rule(geometry_rule, row, notes='No quantified frame length.', emit_warning=False)
        elif item is None and length > 0:
            p.unresolved(row, f'{role}: frame material not identified.')

    wooden = d['wall_int_wooden_frame']
    row = p.add_inventory(FIXED, 'wall_int_frame', WOODEN_FRAME_ITEM if wooden == 1 else None,
                          frame_length(partition, params) if wooden == 1 else 0.0,
                          'm', method='geometry_calculation' if wooden == 1 else 'no_wooden_frame')
    if 'G05' in missing_geometry:
        p.apply_rule('G05', row, notes='No quantified internal frame length.', emit_warning=False)
    elif d['wall_int_area_m2'] > 0:
        if wooden == 0:
            # I08: retain the covering contribution without a frame proxy.
            p.apply_rule('I08', row, notes='No combustible frame assumed.')
        elif wooden is None:
            p.unresolved(row, 'Internal wooden framing observation missing.')

    # ------------------------------------------------------------------
    # Roof tyres are fixed combustibles, but their quantity is a count.
    # A positive reported count is never replaced with an assumed count.
    # ------------------------------------------------------------------
    q = r['tyres_roof_count'] or 0
    row = p.add_inventory(FIXED, 'roof_tyre', ROOF_TYRE_ITEM, q, 'item')
    if d['tyres_on_roof'] == 1 and q == 0:
        p.apply_rule('I13', row, notes='Reported presence retained; no proxy count.')
    elif d['tyres_on_roof'] == 0 and q > 0:
        p.unresolved(row, 'Roof tyre count positive despite reported absence; positive count retained.')
    elif d['tyres_on_roof'] is None and r['tyres_roof_count'] is None:
        p.unresolved(row, 'Neither tyre presence nor quantity reported.')


# -----------------------------------------------------------------------------
# Movable inventory: material proxies, but no fabricated quantities
# -----------------------------------------------------------------------------


def resolve_movable_inventory(p: PreparedDwelling) -> None:
    r = p.raw
    # I03 applies to the dwelling as a whole, NOT to every blank item count.
    # Individual zero/blank counts are routine absence for the preliminary
    # model. No positive counts across all categories indicates a potentially
    # incomplete inventory section; exclude only the movable category from PMFs.
    if not any((r[k] or 0) > 0 for k in MOVABLE_COUNT_FIELDS):
        p.apply_rule('I03', notes='No proxy movable inventory assigned.')

    for role in MOVABLE_TYPES:
        item = r[f'{role}_item_name']
        q = r[f'{role}_count'] or 0
        missing_classification = q > 0 and item is None
        if missing_classification:
            # I04: a positive count establishes presence, so a material proxy
            # may be defensible. Explicit workbook proxy takes precedence over
            # the unique modal identified variant for this survey category.
            candidate = p.inputs.rules['I04']['proxy_item_name'] or p.inputs.modal_items.get(role)
            # An explicit proxy must belong to the same survey item family.
            if candidate is not None and candidate.startswith(role + '_'):
                item = candidate
        row = p.add_inventory(MOVABLE, role, item, q, 'item')
        if missing_classification:
            if item is None:
                p.apply_rule('I04', row, notes='No defensible unique material proxy found.', emit_warning=False)
                row['resolution_method'] = 'retain_unresolved'
                p.unresolved(row, f'{role}: positive count but no defensible material proxy.')
            else:
                p.apply_rule('I04', row, notes=f'Material proxy: {item}; reported quantity retained.')
        elif item is not None and q == 0:
            # I14: the reported quantity takes precedence over the label.
            # A material selection alone is not evidence of a non-zero count.
            p.apply_rule('I14', row, notes='No proxy quantity assigned.')
            p.warn('may_deviation', 'Recorded zero or missing count retained; no numerical comparison with May performed.', row)

    for count_field, item in SINGLE_VARIANT_ITEMS.items():
        p.add_inventory(MOVABLE, item, item, r[count_field] or 0, 'item')


# -----------------------------------------------------------------------------
# Stored fuels: identify, reconcile, then assess missing quantities
# -----------------------------------------------------------------------------


def resolve_fuel_inventory(p: PreparedDwelling) -> None:
    r, mapping = p.raw, p.inputs.energy_mapping
    entries = []
    for use in ENERGY_USES:
        source, quantity = r[f'{use}_energy_source'], r[f'{use}_fuel_quantity']
        mapped = mapping.get(source)
        entries.append(dict(use=use, source=source, q=quantity,
                            item=mapped['item_name'] if mapped else None,
                            status=mapped['mapping_status'] if mapped else 'unresolved',
                            mapping_warning=mapped['warning_code'] if mapped else None, inferred=False))

    # ------------------------------------------------------------------
    # F04: only infer a missing source from an unambiguous matched quantity.
    # Compare the originally identified sources, never propagate an inference
    # to another unidentified source. Do not interpret electricity as fuel.
    # ------------------------------------------------------------------
    original_known = [e.copy() for e in entries if e['status'] == 'mapped']
    for e in entries:
        if e['status'] != 'unresolved' or not (e['q'] or 0) > 0:
            continue
        candidates = {k['item'] for k in original_known
                      if e['use'] in SHARED_SOURCE_USES and k['use'] in SHARED_SOURCE_USES
                      and k['use'] != e['use'] and k['q'] == e['q']
                      and k['item'] in SHARED_SOURCE_ITEMS}
        # If another identified combustible fuel also has that quantity, the
        # match is not unambiguous. Do not use it to fabricate a classification.
        matching_items = {k['item'] for k in original_known if k['q'] == e['q']}
        if len(candidates) == 1 and len(matching_items) == 1:
            e.update(item=next(iter(candidates)), status='mapped', inferred=True)

    # ------------------------------------------------------------------
    # Separate true non-fuels, unresolved sources and identified fuel stocks.
    # ------------------------------------------------------------------
    groups = defaultdict(list)
    for e in entries:
        q = e['q']
        if e['status'] == 'mapped':
            groups[e['item']].append(e)
        elif e['status'] == 'no_stored_fuel':
            # Electricity contributes no stored combustible fuel. Keep only
            # contradictory positive observations as audit contributions.
            if (q or 0) > 0:
                row = p.add_inventory(FUEL, 'stored_fuel', None, 0.0, None, uses=[e['use']])
                p.apply_rule('F08a', row, notes=f'{e["use"]}: reported electricity quantity {q}; ignored.')
        elif (q or 0) > 0:
            # Unknown fuel unit as well as unknown fuel type: leave the
            # model-facing quantity NULL. Its calculated contribution is zero
            # and its original numeric observation remains in staging.
            row = p.add_inventory(FUEL, 'stored_fuel', None, None, None, uses=[e['use']])
            p.apply_rule('F04b', row, notes=f'{e["use"]}: reported quantity {q}; source {e["source"]!r}.')
        # A blank/unknown source without positive quantity is not evidence of
        # a stored stock. No fuel or proxy quantity is added.

    # F08b detects matching numbers across different identified fuels, before
    # reconciliation. Different fuels (and their units) remain independent.
    by_quantity = defaultdict(set)
    for item, group in groups.items():
        for e in group:
            if (e['q'] or 0) > 0:
                by_quantity[e['q']].add(item)

    for item, group in groups.items():
        positive = [e['q'] for e in group if (e['q'] or 0) > 0]
        # F07: count identical positive quantities once, sum DISTINCT values.
        # This is a shared-stock assumption, not a statement that identical
        # purchases are necessarily the same physical stock. Do not divide
        # between energy uses: the physical stock exists only once per dwelling.
        q = math.fsum(sorted(set(positive)))
        row = p.add_inventory(FUEL, 'stored_fuel', item, q, None,
                              uses=[e['use'] for e in group], method='fuel_reconciliation')
        p.apply_rule('F01', row, notes='Energy source mapped using energy_source_mapping; all associated uses retained.')
        if len(group) > 1:
            row['resolution_notes'] = join_notes(row['resolution_notes'],
                f'Associated quantities: {[(e["use"], e["q"]) for e in group]}; consolidated quantity {q:g}.')
        for code in sorted({e['mapping_warning'] for e in group if e['mapping_warning']}):
            p.warn(code, 'Energy source mapping warning.', row)
        inferred = [e['use'] for e in group if e['inferred']]
        if inferred:
            p.apply_rule('F04a', row, notes=f'Inferred {item} for {", ".join(inferred)} from matching quantity.', principal=True)
        if len(positive) > len(set(positive)):
            p.apply_rule('F07', row, notes=f'Positive quantities {positive}; consolidated stock {q:g} {row["reference_unit"]}.',
                         principal=not inferred)
        if not positive:
            # F05 and F06 are assessed AFTER combining all uses of the fuel.
            # Explicit zero with other blanks is F06; all missing is F05.
            # A single known positive quantity satisfies a shared fuel stock.
            if all(e['q'] is None for e in group):
                p.apply_rule('F05', row, notes='All associated quantities missing; no proxy quantity.', principal=True)
            else:
                p.apply_rule('F06', row, notes='At least one explicit zero; no positive quantity or proxy.', principal=True)
        matches = sorted({v for v in positive if len(by_quantity[v]) > 1})
        if matches:
            p.apply_rule('F08b', row, notes=f'Matching quantities across different fuels: {matches}. Both stocks retained.')
        threshold = HIGH_FUEL_QUANTITIES.get(item)
        if threshold is not None:
            flagged = [f'{e["use"]}={e["q"]:g}' for e in group if e['q'] is not None and e['q'] >= threshold]
            if flagged:
                p.apply_rule('F09', row, notes=f'{", ".join(flagged)} {row["reference_unit"]}; review threshold {threshold:g}. No correction.')


# -----------------------------------------------------------------------------
# Preparation and database writes (shared SF model-builder convention)
# -----------------------------------------------------------------------------


def prepare_dwelling_properties(con, *, run_id, overrides=None, include_all=False):
    inputs = load_model_inputs(con, run_id=run_id, overrides=overrides or set(), include_all=include_all)
    prepared = []
    next_inventory_id = 1
    for observation in inputs.observations:
        p = PreparedDwelling(observation, inputs, next_inventory_id)
        missing_geometry = resolve_geometry(p)
        resolve_fixed_inventory(p, missing_geometry)
        resolve_movable_inventory(p)
        resolve_fuel_inventory(p)
        p.finish()
        next_inventory_id = p.next_inventory_id
        prepared.append(p)
    return prepared


def resolve_dwelling_properties(db_path: str | Path, *, apply: bool = False,
                                include_zero_areas: bool = False, include_zero_items: bool = False,
                                include_all: bool = False) -> dict:
    """Prepare the current resolved snapshot and write it only on --apply.

    Reuse the item resolver's read-only preview and cooperative locking pattern.
    All resolved tables are replaced in one transaction; staged records are
    never rewritten. Warning history is retained and linked by run_id.
    """
    db_path = Path(db_path)
    overrides = set()
    if include_zero_areas:
        overrides.update(AREA_OVERRIDE_RULES)
    if include_zero_items:
        overrides.update(ITEM_OVERRIDE_RULES)
    run_id = uuid4().hex
    lock = None
    try:
        if apply:
            lock = acquire_lock(db_path, purpose='Resolve IS dwelling properties')
        con = db_connect(db_path, read_only=not apply)
        try:
            con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
            prepared = prepare_dwelling_properties(con, run_id=run_id, overrides=overrides, include_all=include_all)
            dwellings = [p.dwelling for p in prepared]
            inventory = [row for p in prepared for row in p.inventory]
            assignments = [row for p in prepared for row in p.assignments]
            warnings = [row for p in prepared for row in p.warnings]
            counts = Counter(w['warning_code'] for w in warnings)
            summary = dict(dwellings_processed=len(dwellings),
                           included_default=sum(not r['omit_from_model_default'] for r in dwellings),
                           included_current=sum(not r['omit_from_model'] for r in dwellings),
                           eligible_fixed=sum(r['eligible_fixed'] for r in dwellings),
                           eligible_movable=sum(r['eligible_movable'] for r in dwellings),
                           eligible_fuel=sum(r['eligible_fuel'] for r in dwellings),
                           inventory_rows_prepared=len(inventory),
                           rule_assignments_prepared=len(assignments), warnings_prepared=len(warnings),
                           warning_counts=dict(sorted(counts.items())),
                           dwelling_rows_written=0, inventory_rows_written=0,
                           rule_assignments_written=0, warnings_written=0)
            if apply:
                invalidate_dwelling_results(con)
                if FALLBACK_WARNING in counts and not con.execute(
                        'SELECT 1 FROM warning_definitions WHERE warning_code=?', (FALLBACK_WARNING,)).fetchone():
                    insert_rows(con, 'warning_definitions', [FALLBACK_DEFINITION])
                insert_rows(con, 'dwelling_resolved', dwellings)
                insert_rows(con, 'dwelling_inventory_resolved', inventory)
                insert_rows(con, 'dwelling_rule_assignments', assignments)
                insert_rows(con, 'warnings', warnings)
                con.commit()
                summary.update(dwelling_rows_written=len(dwellings), inventory_rows_written=len(inventory),
                               rule_assignments_written=len(assignments), warnings_written=len(warnings), run_id=run_id)
            else:
                con.rollback()
            return summary
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    finally:
        if lock is not None:
            release_lock(lock)
