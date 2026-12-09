"""Resolve staged IS item/material properties into model-facing stock tables.

The staged inputs remain unchanged. Direct items are evaluated from material
mass fractions; unresolved items use the separately ingested proxy rules.
The SF preparation/write separation, database locking and transactional
rebuild conventions are retained. All calculations are per reference unit,
not per dwelling. No combustion efficiency or emissions factors are applied.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
from pathlib import Path
import sqlite3
from uuid import uuid4

from scripts.db_lock import acquire_lock, release_lock
from scripts.ingest_utils import active_source, db_connect, insert_rows
from scripts.inventory.init_IS_inventory_db import SCHEMA_VERSION
from scripts.inventory.item_resolution import validate_rules


STAGE = 'item_resolution'
FRACTION_TOL = 1e-6  # same tolerance as the ingesters
REQUIRED_TABLES = {
    'sources', 'materials', 'item_dictionary', 'item_components',
    'fixed_geometry', 'item_resolution', 'item_carbon_stock',
    'item_components_resolved', 'warning_definitions', 'warnings',
}

# Fallback definitions, as in the SF event resolver. An explicit workbook
# warning_code takes precedence. Definitions are inserted only on --apply
# and only when used, without replacing user-defined wording.
DEFAULT_WARNINGS = {
    'item_composition_proxy': ('item_material', 'warning',
                               'Item composition estimated using a proxy resolution rule.'),
    'item_carbon_unresolved': ('item_material', 'warning',
                               'One or more required item carbon-stock values remain unresolved.'),
}


@dataclass(frozen=True)
class SpecificProperties:
    """Intensive properties of a material or modelled item composition (per kg)."""
    density: float | None = None
    heat: float | None = None
    carbon: float | None = None
    fossil: float | None = None  # kg fossil C/kg, NOT fraction of total C
    biog: float | None = None


@dataclass
class ItemResult:
    stock: dict
    components: list[dict]
    properties: SpecificProperties
    partial_physical_mass: bool = False


# ---------------------------------------------------------------------------
# Common calculations: NULL is not zero
# ---------------------------------------------------------------------------

def multiply(a: float | None, b: float | None) -> float | None:
    """Known zero contributes zero, even when the other factor is unknown."""
    if a == 0 or b == 0:
        return 0.0
    return None if a is None or b is None else a * b


def complete_sum(values) -> float | None:
    values = list(values)
    return None if not values or any(v is None for v in values) else math.fsum(values)


def ratio(part: float | None, total: float | None) -> float | None:
    """Carbon-origin fraction; undefined for zero carbon."""
    if part is None or total is None or total == 0:
        return None
    return min(1.0, max(0.0, part / total))  # avoid round-off at bounds


def join_notes(*parts) -> str | None:
    return ' | '.join(dict.fromkeys(str(p) for p in parts if p)) or None


def material_properties(row: dict | None) -> SpecificProperties:
    if row is None:
        return SpecificProperties()
    c = row['kgC_kg']  # already on the input as-used basis; no second moisture correction
    return SpecificProperties(
        density=row['density_kg_m3'], heat=row['calorific_value_MJ_kg'],
        carbon=c, fossil=multiply(c, row['ratio_fossil']),
        biog=multiply(c, row['ratio_biog']),
    )


def mass_fractions(values: list[float | None]) -> tuple[list[float | None], bool]:
    """Retain incomplete fractions; normalise only complete near-unity inputs."""
    known = math.fsum(v for v in values if v is not None)
    if known > 1 + FRACTION_TOL:
        raise ValueError('Component mass fractions exceed one.')
    if (values and all(v is not None for v in values)
            and math.isclose(known, 1.0, abs_tol=FRACTION_TOL, rel_tol=0)):
        return [v / known for v in values], True
    return values, False


def weighted_properties(properties: list[SpecificProperties],
                        fractions: list[float | None], complete: bool) -> SpecificProperties:
    if not complete:
        return SpecificProperties()
    def weighted(field):
        return complete_sum(multiply(w, getattr(p, field)) for w, p in zip(fractions, properties))
    # Do not invent a bulk density for a composite object (void space unknown).
    positive = [p for w, p in zip(fractions, properties) if w > 0]
    density = positive[0].density if len(positive) == 1 else None
    return SpecificProperties(density, weighted('heat'), weighted('carbon'),
                              weighted('fossil'), weighted('biog'))


def calculate_reference_mass(item: dict, geometry: dict | None,
                             properties: SpecificProperties) -> tuple[float | None, str, str | None]:
    """Mass per item, m², m, L or kg; dwelling geometry is a later stage."""
    name, unit = item['item_name'], item['reference_unit']
    supplied = item['item_mass_kg']
    if geometry is not None:
        method = geometry['geometry_method']
        if method == 'sheet' and unit == 'm2':
            mass = multiply(multiply(properties.density, geometry['thickness_m']),
                            geometry['coverage_fraction'])
        elif method == 'frame' and unit == 'm':
            mass = multiply(multiply(properties.density, geometry['stud_width_m']),
                            geometry['stud_depth_m'])
        else:
            raise ValueError(f'{name}: unsupported geometry method/reference unit: {method!r}/{unit!r}')
        if supplied is not None and (mass is None or not math.isclose(supplied, mass, rel_tol=FRACTION_TOL, abs_tol=1e-9)):
            raise ValueError(f'{name}: supplied mass conflicts with geometry-derived mass; use one independent input.')
        return mass, f'geometry_{method}', geometry['notes']
    if supplied is not None:
        return supplied, 'specified', None
    if unit == 'L':
        return multiply(properties.density, 0.001), 'density_per_litre', None
    if unit == 'kg':
        return 1.0, 'reference_kg', None
    return None, 'unspecified', None


def component_row(name: str, number: int, *, input_number: int | None,
                  rule_id: int | None, component_name: str | None,
                  material_name: str | None,
                  fraction: float | None, p: SpecificProperties,
                  reference_mass: float | None, notes: str | None) -> dict:
    # Keep only resolved values; input fractions/bases are linked by FK.
    mass = multiply(reference_mass, fraction)
    return dict(
        item_name=name, component_number=number, input_component_number=input_number,
        resolution_id=rule_id, component_name=component_name, material_name=material_name,
        mass_fraction=fraction,
        density_kg_m3=p.density, mass_kg_per_reference_unit=mass,
        calorific_value_MJ_kg=p.heat, fire_load_MJ_per_reference_unit=multiply(mass, p.heat),
        kgC_kg=p.carbon, ratio_fossil=ratio(p.fossil, p.carbon),
        ratio_biog=ratio(p.biog, p.carbon), carbon_total_kg=multiply(mass, p.carbon),
        carbon_fossil_kg=multiply(mass, p.fossil), carbon_biog_kg=multiply(mass, p.biog),
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Resolve direct definitions and proxy rules
# ---------------------------------------------------------------------------

def aggregate_item(item: dict, components: list[dict], p: SpecificProperties,
                   mass: float | None, mass_method: str, complete_composition: bool,
                   *, partial_mass: bool = False, rule_source: str | None = None,
                   method: str, notes: str | None) -> ItemResult:
    # Known partial component contributions remain in the audit table; a total
    # must not silently skip missing values. Known zero stock is an exception.
    def total(field):
        if mass == 0:
            return 0.0
        if not complete_composition:
            return None
        return complete_sum(c[field] for c in components)

    carbon = total('carbon_total_kg')
    fossil = total('carbon_fossil_kg')
    biog = total('carbon_biog_kg')
    # Check carbon conservation when all three estimates are available.
    if None not in (carbon, fossil, biog) and not math.isclose(
            carbon, fossil + biog, abs_tol=1e-8, rel_tol=FRACTION_TOL):
        raise ValueError(f'{item["item_name"]}: fossil + biogenic carbon does not equal total carbon.')
    status = 'unresolved' if None in (carbon, fossil, biog) else ('assumed' if rule_source else 'direct')
    if mass is None and carbon == 0 and fossil == 0 and biog == 0:
        if mass_method == 'unspecified':
            mass_method = 'noncombustible_mass_unknown'
        notes = join_notes(notes, 'Physical mass unknown; modelled combustible carbon is zero.')
    if status == 'unresolved':
        notes = join_notes(notes, 'Incomplete carbon estimate; NULL totals are not zero.')
    stock = dict(
        item_name=item['item_name'], type=item['type'], reference_unit=item['reference_unit'],
        density_kg_m3=p.density, mass_kg_per_reference_unit=mass,
        mass_is_complete=int(mass is not None and not partial_mass),
        mass_resolution_method=mass_method, calorific_value_MJ_kg=p.heat,
        fire_load_MJ_per_reference_unit=total('fire_load_MJ_per_reference_unit'),
        carbon_total_kg=carbon, carbon_fossil_kg=fossil, carbon_biog_kg=biog,
        resolution_status=status, resolution_method=method, resolution_notes=notes,
        warning_codes=None, source_id=item['source_id'], resolution_source_id=rule_source,
    )
    return ItemResult(stock, components, p, partial_mass)


def resolve_direct_item(item: dict, components: list[dict], materials: dict,
                        geometry: dict | None) -> ItemResult:
    name = item['item_name']
    original = [c['mass_contribution'] for c in components]
    fractions, complete = mass_fractions(original)
    props = [material_properties(materials.get(c['material_name'])) for c in components]
    p = weighted_properties(props, fractions, complete)

    # In the current geometry input, each definition describes one material.
    # Do not treat the volume of just one constituent as the whole composite.
    if geometry is not None:
        positive = [c for c, w in zip(components, fractions) if w != 0]
        if (not complete or len(positive) != 1
                or positive[0]['material_name'] != geometry['material_name']):
            raise ValueError(f'{name}: geometry must describe its single modelled material.')
    mass, mass_method, geometry_notes = calculate_reference_mass(item, geometry, p)

    # Explicit input convention for the existing mixed cladding definition:
    # geometry quantifies wood only; the omitted metal is non-combustible.
    # This is not a general rule that fractional area means incomplete mass.
    partial = name == 'covering_metal_wood'
    notes = join_notes(item['notes'], geometry_notes,
                       'Reference mass represents wood only; unquantified metal is non-combustible.' if partial else None,
                       'Component fractions incomplete.' if not complete else None)
    audit = [component_row(
        name, c['component_number'], input_number=c['component_number'], rule_id=None,
        component_name=c['component_name'], material_name=c['material_name'],
        fraction=w, p=cp, reference_mass=mass,
        notes='Modelled wood contribution only.' if partial else None,
    ) for c, w, cp in zip(components, fractions, props)]
    return aggregate_item(item, audit, p, mass, mass_method, complete,
                          partial_mass=partial, method='material_components', notes=notes)


def resolve_proxy_item(item: dict, rules: list[dict], materials: dict,
                       resolve_item, geometry: dict | None) -> ItemResult:
    name = item['item_name']
    basis = rules[0]['split_basis']
    if basis not in ('mass', 'calorific'):
        raise ValueError(f'{name}: split basis {basis!r} is reserved for future implementation.')
    props = []
    proxy_notes = []
    for r in rules:
        if r['proxy_type'] == 'material':
            props.append(material_properties(materials[r['proxy_name']]))
            proxy_notes.append(None)
        elif r['split_fraction'] == 0:
            # A zero-weight dependency need not be resolved (and may form a
            # harmless zero-weight cycle). Its original rule is still audited.
            props.append(SpecificProperties())
            proxy_notes.append('Zero-weight proxy; no contribution.')
        else:
            proxy = resolve_item(r['proxy_name'])
            if proxy.partial_physical_mass:
                raise ValueError(f'{name}: {r["proxy_name"]} describes only part of its physical mass; not a whole-item proxy.')
            props.append(proxy.properties)
            proxy_notes.append(f'Whole-item proxy {r["proxy_name"]}; status={proxy.stock["resolution_status"]}.')
    original = [r['split_fraction'] for r in rules]
    split_error = None
    if basis == 'mass':
        fractions, complete = mass_fractions(original)
    else:
        # Equal calorific shares are not generally equal mass shares.
        # w_i = (s_i / H_i) / sum(s_j / H_j). A positive energy share
        # requires a strictly positive, known specific calorific value.
        invalid = [r['proxy_name'] for r, p in zip(rules, props)
                   if r['split_fraction'] > 0 and (p.heat is None or p.heat <= 0)]
        if invalid:
            fractions = [0.0 if s == 0 else None for s in original]
            complete = False
            split_error = 'Calorific split requires known positive calorific values: ' + ', '.join(invalid)
        else:
            weights = [0.0 if s == 0 else s / p.heat for s, p in zip(original, props)]
            denominator = math.fsum(weights)
            fractions = [w / denominator for w in weights]
            complete = True
    p = weighted_properties(props, fractions, complete)
    if geometry is not None:
        # No current proxy target is geometry-defined. Require explicit future
        # design for such mixtures instead of inventing a composite density.
        raise ValueError(f'{name}: proxy resolution of a geometry-defined item is not implemented.')
    mass, mass_method, mass_notes = calculate_reference_mass(item, None, p)
    audit = [component_row(
        name, i, input_number=None, rule_id=r['resolution_id'],
        component_name=r['proxy_name'],
        material_name=r['proxy_name'] if r['proxy_type'] == 'material' else None,
        fraction=w, p=cp, reference_mass=mass,
        notes=join_notes(r['notes'], pn, split_error),
    ) for i, (r, w, cp, pn) in enumerate(zip(rules, fractions, props, proxy_notes), 1)]
    notes = join_notes(item['notes'], mass_notes, f'{basis} split converted to mass fractions; target reference mass retained.',
                       *(r['notes'] for r in rules), split_error)
    return aggregate_item(item, audit, p, mass, mass_method, complete,
                          rule_source=rules[0]['source_id'], method=f'proxy_{basis}', notes=notes)


# ---------------------------------------------------------------------------
# Prepare results and structured warnings (adapted SF resolver pattern)
# ---------------------------------------------------------------------------

def fetch_table_rows(conn: sqlite3.Connection, table: str) -> list[dict]:
    """Same row-dictionary loading convention as fire_event_resolver.py."""
    conn.row_factory = sqlite3.Row
    return [dict(row) for row in conn.execute(f'SELECT * FROM "{table}"')]


def prepare_item_properties(conn: sqlite3.Connection) -> tuple[list[ItemResult], list[dict], list[dict]]:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = REQUIRED_TABLES - tables
    if missing or conn.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION:
        raise ValueError(f'Expected IS inventory schema v{SCHEMA_VERSION}; missing tables: {sorted(missing)}. Run initialiser.')
    vocab_source = active_source(conn, 'vocab')
    resolution_source = active_source(conn, 'resolution')
    if vocab_source is None or resolution_source is None:
        raise ValueError('Ingest the active vocabulary and resolution workbooks before item resolution.')
    items = {r['item_name']: r for r in fetch_table_rows(conn, 'item_dictionary')}
    materials = {r['material_name']: r for r in fetch_table_rows(conn, 'materials')}
    geometry = {r['item_name']: r for r in fetch_table_rows(conn, 'fixed_geometry')}
    components, rules = defaultdict(list), defaultdict(list)
    for c in sorted(fetch_table_rows(conn, 'item_components'), key=lambda c: c['component_number']):
        components[c['item_name']].append(c)
    rule_rows = sorted(fetch_table_rows(conn, 'item_resolution'), key=lambda r: r['source_row'])
    definitions = {r['warning_code']: r for r in fetch_table_rows(conn, 'warning_definitions')}
    if not items or not materials:
        raise ValueError('No staged item or material definitions; ingest vocabulary first.')
    if any(r['source_id'] != vocab_source for r in [*items.values(), *materials.values()]):
        raise ValueError('Item/material records do not match the active vocabulary source.')
    if any(r['source_id'] != resolution_source for r in rule_rows):
        raise ValueError('Resolution rules do not match the active resolution source.')
    validate_rules(rule_rows, set(items), set(materials), set(definitions))
    for r in rule_rows:
        rules[r['item_name']].append(r)

    # Resolve dependencies once, recursively if a rule uses an item proxy.
    # Cycle checks are shared with rule ingestion; direct items are evaluated first.
    resolved = {}
    def resolve_item(name):
        if name not in resolved:
            if rules[name]:
                resolved[name] = resolve_proxy_item(items[name], rules[name], materials,
                                                    resolve_item, geometry.get(name))
            else:
                resolved[name] = resolve_direct_item(items[name], components[name], materials, geometry.get(name))
        return resolved[name]
    for name in sorted(items, key=lambda n: (bool(rules[n]), n)):
        resolve_item(name)

    new_definitions, warnings = {}, []
    for name, result in sorted(resolved.items()):
        codes = []
        groups = defaultdict(list)
        for r in rules[name]:
            if r['split_fraction'] > 0:
                groups[r['warning_code'] or 'item_composition_proxy'].append(r)
        if result.stock['resolution_status'] == 'unresolved':
            groups.setdefault('item_carbon_unresolved', [])
        for code, contributing_rules in groups.items():
            if code not in definitions:
                category, severity, description = DEFAULT_WARNINGS[code]
                definitions[code] = new_definitions[code] = dict(
                    warning_code=code, warning_category=category,
                    warning_severity=severity, warning_description=description)
            definition = definitions[code]
            codes.append(code)
            # Preserve rule workbook/row provenance where a single rule is
            # responsible. Multiple rows are listed in the resolution text.
            rows = [r['source_row'] for r in contributing_rules]
            source = resolution_source if contributing_rules else (result.stock['resolution_source_id'] or vocab_source)
            warnings.append(dict(
                stage=STAGE, source_id=source, source_row=rows[0] if len(rows) == 1 else None,
                item_name=name, warning_category=definition['warning_category'], warning_code=code,
                warning_severity=definition['warning_severity'], warning_description=definition['warning_description'],
                resolution=join_notes(result.stock['resolution_notes'],
                                      'Resolution workbook rows: ' + ', '.join(map(str, rows)) if rows else None),
            ))
        result.stock['warning_codes'] = ';'.join(sorted(codes)) or None
    return list(resolved.values()), list(new_definitions.values()), warnings


# ---------------------------------------------------------------------------
# Transactional rebuild (SF model-builder convention)
# ---------------------------------------------------------------------------

def resolve_item_properties(db_path: str | Path, *, apply: bool = False) -> dict:
    """Prepare item results; rebuild both target tables only when apply=True.

    Applied runs hold the existing cooperative DB lock throughout calculation
    and write, and use one transaction. Warnings are append-only run history;
    the current stock table carries the current warning codes. Preview uses a
    read-only connection and changes neither outputs nor warning definitions.
    """
    db_path = Path(db_path)
    lock = None
    try:
        if apply:
            lock = acquire_lock(db_path, purpose='Resolve IS item properties')
        conn = db_connect(db_path, read_only=not apply)
        try:
            conn.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
            results, new_definitions, warnings = prepare_item_properties(conn)
            stocks = [r.stock for r in results]
            components = [c for r in results for c in r.components]
            summary = {
                'items_processed': len(stocks),
                'direct_items': sum(r['resolution_status'] == 'direct' for r in stocks),
                'assumed_items': sum(r['resolution_status'] == 'assumed' for r in stocks),
                'unresolved_items': sum(r['resolution_status'] == 'unresolved' for r in stocks),
                'component_rows_prepared': len(components),
                'items_with_incomplete_physical_mass': sum(not r['mass_is_complete'] for r in stocks),
                'items_with_unknown_fire_load': sum(r['fire_load_MJ_per_reference_unit'] is None for r in stocks),
                'warnings_prepared': len(warnings),
                'unresolved_item_names': ', '.join(sorted(r['item_name'] for r in stocks if r['resolution_status'] == 'unresolved')) or 'none',
                'item_carbon_stock_rows_written': 0,
                'item_components_resolved_rows_written': 0,
                'warnings_written': 0,
            }
            if apply:
                # Replace derived outputs atomically. Never alter staged inputs.
                conn.execute('DELETE FROM item_components_resolved')
                conn.execute('DELETE FROM item_carbon_stock')
                insert_rows(conn, 'item_carbon_stock', stocks)
                insert_rows(conn, 'item_components_resolved', components)
                insert_rows(conn, 'warning_definitions', new_definitions)
                run_id = uuid4().hex
                insert_rows(conn, 'warnings', [{**w, 'run_id': run_id} for w in warnings])
                conn.commit()
                summary.update(item_carbon_stock_rows_written=len(stocks),
                               item_components_resolved_rows_written=len(components),
                               warnings_written=len(warnings), run_id=run_id)
            else:
                conn.rollback()
            return summary
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    finally:
        if lock is not None:
            release_lock(lock)
