"""Invalidate PMFs and their calculated stock/load outputs transactionally.

These grouped results have no survey-dwelling foreign key. Upstream input or
PMF replacement must explicitly clear the dependent results, including pooled
rows. Keep the four PMF table names separate: the distribution builder also
uses STATISTICAL_TABLES to construct and populate its own output dictionaries.
"""
import sqlite3


STATISTICAL_TABLES = (
    'item_quantity_pmf',
    'item_quantity_summary',
    'dwelling_geometry_pmf',
    'dwelling_geometry_summary',
)

OUTPUT_TABLES = (
    'dwelling_item_carbon_stock',
    'dwelling_carbon_stock',
    'dwelling_item_fuel_load',
    'dwelling_fuel_load',
)


def _calculated_tables_present(con: sqlite3.Connection) -> bool:
    """Allow the untouched v7 layout, but reject partial/missing v8 outputs.

    This explicit compatibility case lets the helper be installed before the
    initializer is run. No missing-table error is swallowed on a v8 database.
    Validate the entire set before the first deletion so an incomplete schema
    cannot cause a partially invalidated result set.
    """
    tables = {row[0] for row in con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )}
    expected = set(OUTPUT_TABLES)
    found = tables & expected
    version = con.execute('PRAGMA user_version').fetchone()[0]
    if version == 7 and not found:
        return False
    if version != 8 or found != expected:
        missing = ', '.join(sorted(expected - found)) or 'none'
        raise ValueError(
            f'Expected complete schema-v8 calculated outputs (found v{version}; '
            f'missing: {missing}). Run the matching IS database initializer.'
        )
    return True


def invalidate_calculated_results(con: sqlite3.Connection) -> int:
    """Clear the four PMF-derived stock/load tables; return rows deleted.

    A stock builder rebuilding only one output family should replace its own
    family tables, rather than clearing a separately built current family.
    """
    if not _calculated_tables_present(con):
        return 0
    return sum(con.execute(f'DELETE FROM {table}').rowcount
               for table in OUTPUT_TABLES)


def invalidate_statistical_results(con: sqlite3.Connection) -> int:
    """Clear calculated outputs first, then all four PMF/summary tables.

    The upstream ingester or model builder owns the lock and transaction. This
    helper never commits, so invalidation rolls back with a failed replacement.
    """
    count = invalidate_calculated_results(con)
    return count + sum(con.execute(f'DELETE FROM {table}').rowcount
                       for table in STATISTICAL_TABLES)
