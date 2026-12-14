from __future__ import annotations

"""Presentation-only figures for the IS dwelling inventory report.

The public interface follows the SF reporting module. All values come from
prepared report tables: this module does not query SQLite, reconstruct PMFs
or calculate carbon, energy or density statistics.

Most item figures have two distinct display rows. The darker bar is its mean over all
eligible dwellings, including absence zeros. The lighter row below spans the
conditional Q25–Q75 among positive quantities, with a median tick. These are
different populations: the conditional interval is never stretched to contain
the unconditional mean. Quantity panels retain native reference units. Carbon
and energy panels use their common output unit; conditional zero values remain
valid when an item is present but contributes no carbon or combustible energy.
Combined emissions figures place biogenic and fossil means/conditional ranges
on four rows per item, sharing its label and presence statistics. These figures
use one A4 portrait page; total CO2 remains in separate blue figures.
The pooled inventory-type comparison stacks stored biogenic and fossil means;
its whole-dwelling total retains the three separate category sample sizes.
"""

from dataclasses import dataclass
import math
from pathlib import Path
import textwrap
from typing import Any

from scripts.fire.report_styles import PLOT_PALETTES


# Plot appearance. Keep display choices together for easy local adjustment.
FONT_FAMILY = 'DejaVu Sans'
BASE_FONT_SIZE = 10.5
TITLE_FONT_SIZE = 19
PANEL_FONT_SIZE = 11.5
ITEM_FONT_SIZE = 10.5
VALUE_FONT_SIZE = 10
NOTE_FONT_SIZE = 9
FIGURE_WIDTH_IN = 13.0
ROW_HEIGHT_IN = 0.56
HEADER_HEIGHT_IN = 1.55
FOOTER_HEIGHT_IN = 0.56
PANEL_TOP_IN = 0.34
PANEL_BOTTOM_IN = 0.56
PANEL_GAP_IN = 0.18
LEFT_MARGIN_IN = 3.05
RIGHT_MARGIN_IN = 2.10
ITEM_LABEL_WRAP = 29
PNG_DPI = 300
MEAN_COLOR = '#263E57'
IQR_COLOR = '#B8CDD9'
MEDIAN_COLOR = '#426B82'
TEXT_COLOR = '#243746'
SECONDARY_TEXT_COLOR = '#62717D'
GRID_COLOR = '#E6EBEF'
MEAN_BAR_HEIGHT = 0.25
IQR_BAR_HEIGHT = 0.14
MEAN_ROW_OFFSET = -0.17
CONDITIONAL_ROW_OFFSET = 0.18

# Compact four-row emissions layout. A4 portrait is fixed at export, so the
# current largest category (28 movable items) fits one page without scaling
# down the shared item labels or presence text. Only mean annotations and
# statistical marks are smaller than the ordinary two-row inventory plots.
EMISSION_PAGE_WIDTH_IN = 210 / 25.4
EMISSION_PAGE_HEIGHT_IN = 297 / 25.4
EMISSION_PAGE_LEFT_IN = 2.35
EMISSION_PAGE_RIGHT_IN = 1.65
EMISSION_PAGE_TOP_IN = 1.90
EMISSION_PAGE_BOTTOM_IN = 1.25
EMISSION_ITEM_LABEL_WRAP = 25
EMISSION_VALUE_FONT_SIZE = 8
EMISSION_MEAN_BAR_HEIGHT = 0.14
EMISSION_IQR_BAR_HEIGHT = 0.075
EMISSION_MEDIAN_MARKER_SIZE = 5.2
EMISSION_ORIGIN_OFFSETS = ((-0.33, -0.11), (0.11, 0.33))

CATEGORY_ORDER = ('item_fixed', 'item_movable', 'item_fuel')
CATEGORY_TITLES = {
    'item_fixed': 'Fixed inventory',
    'item_movable': 'Movable inventory',
    'item_fuel': 'Stored fuels',
}
PLOT_NAMES = {
    'item_fixed': 'item_fixed',
    'item_movable': 'item_movable',
    'item_fuel': 'item_fuel',
}
CATEGORY_FILE_SUFFIXES = {
    'item_fixed': 'fixed', 'item_movable': 'movable', 'item_fuel': 'stored',
}
UNIT_ORDER = ('m2', 'm', 'L', 'kg', 'item')
UNIT_LABELS = {'item': 'items', 'm2': 'm²', 'm': 'm', 'L': 'L', 'kg': 'kg'}
UNIT_TITLES = {
    'item': 'Item counts', 'm2': 'Area quantities', 'm': 'Length quantities',
    'L': 'Volume quantities', 'kg': 'Mass quantities',
}


@dataclass(frozen=True)
class GeneratedPlot:
    """One created figure, with optional PNG and vector PDF export paths."""

    name: str
    title: str
    figure: Any
    path: Path | None
    pdf_path: Path | None = None


def _number(value: Any, field: str, item_name: str) -> float | None:
    """Validate a stored plotting value without replacing missing values."""
    if value is None:
        return None
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f'{item_name}: {field} must be a finite non-negative value or NULL.')
    return result


def _quantity_text(value: float) -> str:
    """Compact annotations; retain small non-zero means rather than print zero."""
    if value == 0:
        return '0'
    if value < 0.01 or value >= 10000:
        return f'{value:.3g}'
    if value < 1:
        return f'{value:.3f}'.rstrip('0').rstrip('.')
    if value < 100:
        return f'{value:.2f}'.rstrip('0').rstrip('.')
    return f'{value:,.1f}'.rstrip('0').rstrip('.')


def _prepared_rows(table: Any, metric: dict | None = None) -> list[dict[str, Any]]:
    """Copy report values into plotting rows without changing source rows.

    A metric maps stored output columns onto the existing item-plot interface.
    Quantity > 0 defines the conditional population for every output type.
    Consequently only quantity quartiles must be strictly positive.
    """
    rows = []
    seen = set()
    fields = {
        'quantity_mean': metric['mean'] if metric else 'quantity_mean',
        'quantity_q25_if_present': metric['q25'] if metric else 'quantity_q25_if_present',
        'quantity_median_if_present': metric['median'] if metric else 'quantity_median_if_present',
        'quantity_q75_if_present': metric['q75'] if metric else 'quantity_q75_if_present',
    }
    for original in table.rows:
        row = dict(original)
        item = str(row['item_name'])
        category = row['item_category']
        unit = row['reference_unit']
        if category not in CATEGORY_TITLES or unit not in UNIT_LABELS:
            raise ValueError(f'{item}: unsupported inventory category or reference unit.')
        if row.get('settlement_code') is not None:
            raise ValueError(f'{item}: pooled item plots require pooled summary rows.')
        key = (category, item)
        if key in seen:
            raise ValueError(f'{item}: plot input must have one summary row per category/item.')
        seen.add(key)
        for target, source in fields.items():
            row[target] = _number(original.get(source), source, item)
        row['occurrence_probability'] = _number(
            row.get('occurrence_probability'), 'occurrence_probability', item)
        n, present = row['n_observations'], row['n_present']
        if (not isinstance(n, (int, float)) or not math.isfinite(n)
                or not isinstance(present, (int, float)) or not math.isfinite(present)
                or int(n) != n or int(present) != present or not 0 <= present <= n):
            raise ValueError(f'{item}: positive and eligible sample sizes are inconsistent.')
        n, present = int(n), int(present)
        row['n_observations'], row['n_present'] = n, present
        if row['occurrence_probability'] is not None and row['occurrence_probability'] > 1:
            raise ValueError(f'{item}: occurrence_probability exceeds one.')
        conditional = tuple(row[field] for field in (
            'quantity_q25_if_present', 'quantity_median_if_present', 'quantity_q75_if_present'))
        if n == 0 and (row['quantity_mean'] is not None
                       or row['occurrence_probability'] is not None):
            raise ValueError(f'{item}: an unobserved population cannot have a numeric mean or occurrence.')
        if present == 0 and any(value is not None for value in conditional):
            raise ValueError(f'{item}: conditional quartiles require positive-quantity observations.')
        if all(value is not None for value in conditional):
            q25, median, q75 = conditional
            if not 0 <= q25 <= median <= q75 or (metric is None and q25 == 0):
                raise ValueError(f'{item}: conditional quartiles are not ordered.')
        row['conditional_values'] = conditional
        row['label'] = textwrap.fill(str(row.get('item_label') or item.replace('_', ' ')),
                                     width=ITEM_LABEL_WRAP, break_long_words=False,
                                     break_on_hyphens=False)
        rows.append(row)
    return rows


def _draw_unit_panel(ax: Any, rows: list[dict[str, Any]], unit: str, *,
                     metric: dict | None = None, palette: dict | None = None) -> None:
    """Draw supplied means and conditional intervals on separate display rows."""
    from matplotlib.ticker import MaxNLocator

    palette = palette or PLOT_PALETTES['item']

    # Sort reproducibly, putting the largest unconditional means first.
    # This is a display order only; the input report tables remain unchanged.
    rows.sort(key=lambda row: (row['quantity_mean'] is None,
                              -(row['quantity_mean'] or 0), str(row['item_name'])))
    extent_values = [value for row in rows for value in
                     (row['quantity_mean'], *row['conditional_values']) if value is not None]
    maximum = max(extent_values, default=0)
    right_limit = maximum * 1.16 if maximum > 0 else 1.0
    ax.set_xlim(0, right_limit)
    ax.set_ylim(len(rows) - 0.47, -0.53)
    ax.set_yticks(range(len(rows)), [row['label'] for row in rows])
    ax.tick_params(axis='y', length=0, pad=12, labelsize=ITEM_FONT_SIZE)
    ax.tick_params(axis='x', colors=SECONDARY_TEXT_COLOR, labelsize=NOTE_FONT_SIZE)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, min_n_ticks=3))
    xlabel = (f'{metric["title"]} per dwelling ({unit})' if metric else
              f'Quantity per dwelling ({UNIT_LABELS[unit]})')
    panel_title = (f'{metric["title"]} · {unit}' if metric else
                   f'{UNIT_TITLES[unit]} · {UNIT_LABELS[unit]}')
    ax.set_xlabel(xlabel,
                  fontsize=BASE_FONT_SIZE, labelpad=8, color=TEXT_COLOR)
    ax.set_title(panel_title, loc='left',
                 fontsize=PANEL_FONT_SIZE, fontweight='bold', color=TEXT_COLOR, pad=12)
    ax.grid(axis='x', color=GRID_COLOR, linewidth=0.75)
    ax.set_axisbelow(True)
    for side in ('top', 'right', 'left'):
        ax.spines[side].set_visible(False)
    ax.spines['bottom'].set_color(GRID_COLOR)
    ax.text(1.035, 1.025, 'Present (%) · n+/n', transform=ax.transAxes,
            ha='left', va='bottom', fontsize=NOTE_FONT_SIZE,
            color=SECONDARY_TEXT_COLOR, fontweight='bold')

    for index, row in enumerate(rows):
        y_mean = index + MEAN_ROW_OFFSET
        y_conditional = index + CONDITIONAL_ROW_OFFSET
        mean, n, present = row['quantity_mean'], row['n_observations'], row['n_present']
        if n == 0:
            ax.annotate('No eligible observations', (0, y_mean), xytext=(5, 0),
                        textcoords='offset points', va='center', fontsize=VALUE_FONT_SIZE,
                        color=SECONDARY_TEXT_COLOR)
        elif mean is None:
            ax.annotate('Mean unavailable', (0, y_mean), xytext=(5, 0),
                        textcoords='offset points', va='center', fontsize=VALUE_FONT_SIZE,
                        color=SECONDARY_TEXT_COLOR)
        else:
            ax.barh(y_mean, mean, height=MEAN_BAR_HEIGHT, color=palette['mean'],
                    edgecolor='none', zorder=3)
            ax.annotate(_quantity_text(mean), (mean, y_mean), xytext=(5, 0),
                        textcoords='offset points', va='center', fontsize=VALUE_FONT_SIZE,
                        color=palette['mean'], clip_on=False)

        q25, median, q75 = row['conditional_values']
        if n > 0 and present == 0:
            ax.annotate('No positive quantities', (0, y_conditional), xytext=(5, 0),
                        textcoords='offset points', va='center', fontsize=NOTE_FONT_SIZE,
                        color=SECONDARY_TEXT_COLOR)
        elif n > 0 and present > 0:
            if all(value is not None for value in (q25, median, q75)):
                ax.barh(y_conditional, q75 - q25, left=q25, height=IQR_BAR_HEIGHT,
                        color=palette['iqr'], edgecolor='none', zorder=3)
                # An equal Q25/Q75 appears as the median tick; no range is invented.
                ax.plot(median, y_conditional, marker='|', markersize=10,
                        markeredgewidth=1.7, color=palette['median'], linestyle='none',
                        zorder=4, clip_on=False)
            else:
                ax.annotate('Positive-quantity quartiles unavailable', (0, y_conditional),
                            xytext=(5, 0), textcoords='offset points', va='center',
                            fontsize=NOTE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)

        probability = row['occurrence_probability']
        occurrence = '—' if probability is None or n == 0 else f'{100 * probability:.1f}%'
        meta = f'{occurrence} · {present}/{n}'
        ax.text(1.035, y_mean, meta, transform=ax.get_yaxis_transform(),
                ha='left', va='center', fontsize=VALUE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)


def _create_category_figure(category: str, rows: list[dict[str, Any]],
                            output_dir: Path | None, *, metric: dict | None = None,
                            output_type: str = 'item',
                            close_after_save: bool = False) -> GeneratedPlot:
    import matplotlib.pyplot as plt
    from matplotlib.legend_handler import HandlerTuple
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    palette = PLOT_PALETTES[output_type]
    panels = ([(metric['unit'], rows)] if metric else
              [(unit, [row for row in rows if row['reference_unit'] == unit])
               for unit in UNIT_ORDER])
    panels = [(unit, values) for unit, values in panels if values]
    panel_heights = [len(values) * ROW_HEIGHT_IN + PANEL_TOP_IN + PANEL_BOTTOM_IN
                     for _, values in panels]
    footer_height = 0.78 if metric else FOOTER_HEIGHT_IN
    height = (HEADER_HEIGHT_IN + footer_height + sum(panel_heights)
              + PANEL_GAP_IN * max(0, len(panels) - 1))
    title_prefix = metric['title'] if metric else 'Item quantities'
    title = f'{title_prefix} — {CATEGORY_TITLES[category].lower()}: all settlements'
    fig = plt.figure(figsize=(FIGURE_WIDTH_IN, height), facecolor='white')
    fig.text(0.045, 1 - 0.25 / height, title, fontsize=TITLE_FONT_SIZE,
             color=TEXT_COLOR, fontweight='bold', ha='left', va='top')

    # The two handles represent different populations, not an error bar on a mean.
    conditional_handle = (
        Patch(facecolor=palette['iqr'], edgecolor='none'),
        Line2D([], [], color=palette['median'], marker='|', markersize=10,
               markeredgewidth=1.7, linestyle='none'),
    )
    fig.legend(
        handles=[Patch(facecolor=palette['mean'], edgecolor='none'), conditional_handle],
        labels=['Mean: all eligible dwellings (zeros included)',
                'Q25–Q75 and median: dwellings with quantity > 0'],
        handler_map={tuple: HandlerTuple(ndivide=1)},
        loc='upper left', bbox_to_anchor=(0.045, 1 - 0.66 / height),
        frameon=False, fontsize=BASE_FONT_SIZE, handlelength=2.5,
        borderaxespad=0, labelspacing=0.65,
    )

    top = height - HEADER_HEIGHT_IN
    plot_width = FIGURE_WIDTH_IN - LEFT_MARGIN_IN - RIGHT_MARGIN_IN
    for (unit, values), panel_height in zip(panels, panel_heights):
        axes_bottom = top - panel_height + PANEL_BOTTOM_IN
        axes_height = len(values) * ROW_HEIGHT_IN
        ax = fig.add_axes([LEFT_MARGIN_IN / FIGURE_WIDTH_IN, axes_bottom / height,
                           plot_width / FIGURE_WIDTH_IN, axes_height / height])
        _draw_unit_panel(ax, values, unit, metric=metric, palette=palette)
        top -= panel_height + PANEL_GAP_IN

    footer = ('n = eligible dwellings; n+ = dwellings with a positive quantity. '
              'Quartiles describe variation, not confidence intervals. '
              'Maxima: see the workbook item summary.')
    if metric:
        footer = ('n = eligible dwellings; n+ = dwellings with a positive item quantity. '
                  'Quartiles describe variation, not confidence intervals.\n'
                  'Conditional carbon or energy can be zero when an item is present.')
        footer = metric.get('footer', footer)
    fig.text(0.045, 0.20 / height, footer,
             ha='left', va='bottom', color=SECONDARY_TEXT_COLOR, fontsize=NOTE_FONT_SIZE)
    name = (f'{metric["name_prefix"]}_{CATEGORY_FILE_SUFFIXES[category]}'
            if metric else PLOT_NAMES[category])
    return _finish_figure(fig, name, title, output_dir, close_after_save=close_after_save)


def _finish_figure(fig: Any, name: str, title: str, output_dir: Path | None, *,
                   close_after_save: bool = False, fixed_page_size: bool = False) -> GeneratedPlot:
    """Save the same figure in raster/vector formats and release export memory."""
    import matplotlib.pyplot as plt

    path = pdf_path = None
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / f'{name}.png'
        pdf_path = output_dir / f'{name}.pdf'
        try:
            save_options = ({'bbox_inches': None} if fixed_page_size else
                            {'bbox_inches': 'tight', 'pad_inches': 0.20})
            fig.savefig(path, dpi=PNG_DPI, facecolor='white', **save_options)
            fig.savefig(pdf_path, facecolor='white', **save_options)
        except Exception:
            plt.close(fig)
            raise
        if close_after_save:
            plt.close(fig)
            # Retaining the renderer through GeneratedPlot would otherwise hold
            # a 300-dpi image for every exported figure until the command exits.
            fig = None
    return GeneratedPlot(name=name, title=title, figure=fig, path=path, pdf_path=pdf_path)


def _prepared_emission_origin_rows(table: Any, settings: dict) -> list[dict[str, Any]]:
    """Pair two stored carbon-origin series with one shared inventory identity.

    Use the same validation as the single-metric figures. The total mean is
    retained only for the shared display order; no emissions statistics are
    recomputed, and one unknown origin never becomes an invented zero.
    """
    metrics = settings['origin_metrics']
    if tuple(metric['key'] for metric in metrics) != ('biog', 'fossil'):
        raise ValueError('Combined emission plots require biogenic then fossil series.')
    rows = _prepared_rows(table, settings['total_metric'])
    origin_rows = [
        {(row['item_category'], row['item_name']): row
         for row in _prepared_rows(table, metric)} for metric in metrics
    ]
    for row in rows:
        identity = (row['item_category'], row['item_name'])
        row['origin_statistics'] = [{
            'mean': prepared[identity]['quantity_mean'],
            'conditional_values': prepared[identity]['conditional_values'],
        } for prepared in origin_rows]
        row['label'] = textwrap.fill(
            str(row.get('item_label') or row['item_name'].replace('_', ' ')),
            width=EMISSION_ITEM_LABEL_WRAP, break_long_words=False, break_on_hyphens=False,
        )
    return rows


def _create_emission_origins_figure(category: str, rows: list[dict[str, Any]],
                                    settings: dict, output_dir: Path | None, *,
                                    close_after_save: bool = False) -> GeneratedPlot:
    """One shared item label and occurrence entry for four carbon-origin rows."""
    import matplotlib.pyplot as plt
    from matplotlib.legend_handler import HandlerTuple
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    from matplotlib.ticker import MaxNLocator

    rows = sorted(rows, key=lambda row: (row['quantity_mean'] is None,
                                        -(row['quantity_mean'] or 0), str(row['item_name'])))
    metrics = settings['origin_metrics']
    palettes = [PLOT_PALETTES[metric['palette']] for metric in metrics]
    width, height = EMISSION_PAGE_WIDTH_IN, EMISSION_PAGE_HEIGHT_IN
    title = 'Biogenic and fossil CO2 emissions'
    subtitle = f"Central scenario · {CATEGORY_TITLES[category]} · All settlements"
    fig = plt.figure(figsize=(width, height), facecolor='white')
    fig.text(0.30 / width, 1 - 0.25 / height, title, fontsize=TITLE_FONT_SIZE,
             color=TEXT_COLOR, fontweight='bold', ha='left', va='top')
    fig.text(0.30 / width, 1 - 0.65 / height, subtitle, fontsize=PANEL_FONT_SIZE,
             color=TEXT_COLOR, ha='left', va='top')
    mean_handles = [Patch(facecolor=palette['mean'], edgecolor='none') for palette in palettes]
    conditional_handles = [(
        Patch(facecolor=palette['iqr'], edgecolor='none'),
        Line2D([], [], color=palette['median'], marker='|', markersize=8,
               markeredgewidth=1.5, linestyle='none'),
    ) for palette in palettes]
    # Column-major legend order: each displayed row describes one carbon origin.
    fig.legend(
        handles=[*mean_handles, *conditional_handles],
        labels=[f"{metric['label']} mean" for metric in metrics]
               + [f"{metric['label']} Q25–Q75 and median" for metric in metrics],
        handler_map={tuple: HandlerTuple(ndivide=1)}, ncol=2,
        loc='upper left', bbox_to_anchor=(0.30 / width, 1 - 0.98 / height),
        frameon=False, fontsize=BASE_FONT_SIZE, handlelength=2.2,
        borderaxespad=0, labelspacing=0.5, columnspacing=1.6,
    )

    plot_width = width - EMISSION_PAGE_LEFT_IN - EMISSION_PAGE_RIGHT_IN
    plot_height = height - EMISSION_PAGE_TOP_IN - EMISSION_PAGE_BOTTOM_IN
    ax = fig.add_axes([EMISSION_PAGE_LEFT_IN / width, EMISSION_PAGE_BOTTOM_IN / height,
                       plot_width / width, plot_height / height])
    extent = [value for row in rows for series in row['origin_statistics']
              for value in (series['mean'], *series['conditional_values']) if value is not None]
    maximum = max(extent, default=0)
    ax.set_xlim(0, maximum * 1.16 if maximum > 0 else 1.0)
    ax.set_ylim(len(rows) - 0.50, -0.50)
    ax.set_yticks(range(len(rows)), [row['label'] for row in rows])
    ax.tick_params(axis='y', length=0, pad=12, labelsize=ITEM_FONT_SIZE)
    for label in ax.get_yticklabels():
        label.set_linespacing(1.05)
    ax.tick_params(axis='x', colors=SECONDARY_TEXT_COLOR, labelsize=NOTE_FONT_SIZE)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=3))
    ax.set_xlabel('CO2 emissions per dwelling (kg CO2)', fontsize=BASE_FONT_SIZE,
                  color=TEXT_COLOR, labelpad=8)
    ax.grid(axis='x', color=GRID_COLOR, linewidth=0.75)
    ax.set_axisbelow(True)
    for side in ('top', 'right', 'left'):
        ax.spines[side].set_visible(False)
    ax.spines['bottom'].set_color(GRID_COLOR)
    ax.text(1.035, 1.012, 'Present (%) · n+/n', transform=ax.transAxes,
            ha='left', va='bottom', fontsize=NOTE_FONT_SIZE,
            color=SECONDARY_TEXT_COLOR, fontweight='bold')

    for index, row in enumerate(rows):
        n, present = row['n_observations'], row['n_present']
        for series, palette, offsets in zip(row['origin_statistics'], palettes,
                                            EMISSION_ORIGIN_OFFSETS):
            mean_y, conditional_y = (index + offset for offset in offsets)
            mean = series['mean']
            if n == 0 or mean is None:
                note = 'No eligible observations' if n == 0 else 'Mean unavailable'
                ax.annotate(note, (0, mean_y), xytext=(4, 0), textcoords='offset points',
                            va='center', fontsize=EMISSION_VALUE_FONT_SIZE,
                            color=SECONDARY_TEXT_COLOR)
            else:
                ax.barh(mean_y, mean, height=EMISSION_MEAN_BAR_HEIGHT,
                        color=palette['mean'], edgecolor='none', zorder=3)
                ax.annotate(_quantity_text(mean), (mean, mean_y), xytext=(4, 0),
                            textcoords='offset points', va='center',
                            fontsize=EMISSION_VALUE_FONT_SIZE, color=palette['mean'],
                            clip_on=False)
            q25, median, q75 = series['conditional_values']
            if n > 0 and present == 0:
                ax.annotate('No positive quantities', (0, conditional_y), xytext=(4, 0),
                            textcoords='offset points', va='center',
                            fontsize=EMISSION_VALUE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)
            elif n > 0 and present > 0:
                if all(value is not None for value in (q25, median, q75)):
                    ax.barh(conditional_y, q75 - q25, left=q25,
                            height=EMISSION_IQR_BAR_HEIGHT, color=palette['iqr'],
                            edgecolor='none', zorder=3)
                    ax.plot(median, conditional_y, marker='|',
                            markersize=EMISSION_MEDIAN_MARKER_SIZE, markeredgewidth=1.4,
                            color=palette['median'], linestyle='none', zorder=4,
                            clip_on=False)
                else:
                    ax.annotate('Quartiles unavailable', (0, conditional_y), xytext=(4, 0),
                                textcoords='offset points', va='center',
                                fontsize=EMISSION_VALUE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)
        probability = row['occurrence_probability']
        occurrence = '—' if probability is None or n == 0 else f'{100 * probability:.1f}%'
        ax.text(1.035, index, f'{occurrence} · {present}/{n}',
                transform=ax.get_yaxis_transform(), ha='left', va='center',
                fontsize=VALUE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)

    footer = (
        'Means include valid absence zeros. n = eligible dwellings; n+ = positive item quantities.\n'
        'Ranges: Q25–Q75 and median among dwellings with item quantity > 0.\n'
        'Central parameters held fixed. Item variation, not parameter uncertainty; present items can emit zero CO2.'
    )
    fig.text(0.30 / width, 0.20 / height, footer, ha='left', va='bottom',
             color=SECONDARY_TEXT_COLOR, fontsize=NOTE_FONT_SIZE)
    name = f"{settings['origin_name_prefix']}_{CATEGORY_FILE_SUFFIXES[category]}"
    return _finish_figure(fig, name, f'{title} — {subtitle}', output_dir,
                          close_after_save=close_after_save, fixed_page_size=True)


def _create_stacked_figure(settings: dict, output_dir: Path | None, *,
                           close_after_save: bool = False) -> GeneratedPlot:
    """Display stored category contributions and totals on a common axis.

    The sum used to position stacked rectangles is presentation geometry.
    Labels use the supplied stored total. If any contribution or its total
    is unknown, the row is explicitly unavailable and no partial bar is drawn.
    """
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import MaxNLocator

    segments = list(settings['segments'])
    palette = PLOT_PALETTES[settings['output_type']]
    colours = palette['stacked']
    if len(segments) != len(colours):
        raise ValueError('Settlement plots require one colour per registered inventory segment.')
    rows = []
    seen = set()
    for original in settings['rows']:
        row = dict(original)
        group = row['settlement_code']
        if group in seen:
            raise ValueError(f'Duplicate settlement plot group: {group!r}.')
        seen.add(group)
        label = str(row.get('label') or group or 'All settlements (pooled)')
        if group is None and 'pooled' not in label.lower():
            label += ' (pooled)'
        row['plot_label'] = textwrap.fill(label, width=ITEM_LABEL_WRAP, break_long_words=False,
                                          break_on_hyphens=False)
        row['plot_values'] = tuple(_number(row.get(segment['column']), segment['column'], label)
                                   for segment in segments)
        row['plot_total'] = _number(row.get(settings['total_column']), settings['total_column'], label)
        row['plot_complete'] = (row['plot_total'] is not None
                                and all(value is not None for value in row['plot_values']))
        if row['plot_complete'] and not math.isclose(
                math.fsum(row['plot_values']), row['plot_total'], rel_tol=1e-8, abs_tol=1e-8):
            raise ValueError(f'{label}: plotted contributions disagree with the stored total.')
        rows.append(row)
    if not rows:
        raise ValueError('Settlement plot has no prepared rows.')
    # Preserve report settlement order and separate the pooled survey visually.
    rows = ([row for row in rows if row['settlement_code'] is not None]
            + [row for row in rows if row['settlement_code'] is None])
    positions = [i + (0.55 if row['settlement_code'] is None and i else 0)
                 for i, row in enumerate(rows)]
    footer_height, header_height, row_height = 1.15, 1.30, 0.52
    body_height = (len(rows) + (0.55 if len(rows) > 1 and None in seen else 0)) * row_height
    height = header_height + footer_height + body_height
    fig = plt.figure(figsize=(FIGURE_WIDTH_IN, height), facecolor='white')
    title = str(settings['title'])
    fig.text(0.045, 1 - 0.25 / height, title, fontsize=TITLE_FONT_SIZE,
             color=TEXT_COLOR, fontweight='bold', ha='left', va='top')
    fig.legend(handles=[Patch(facecolor=colour, edgecolor='none') for colour in colours],
               labels=[segment['label'] for segment in segments], loc='upper left',
               bbox_to_anchor=(0.045, 1 - 0.66 / height), ncol=len(segments),
               frameon=False, fontsize=BASE_FONT_SIZE, handlelength=2.5,
               borderaxespad=0, columnspacing=1.8)
    plot_width = FIGURE_WIDTH_IN - LEFT_MARGIN_IN - RIGHT_MARGIN_IN
    ax = fig.add_axes([LEFT_MARGIN_IN / FIGURE_WIDTH_IN, footer_height / height,
                       plot_width / FIGURE_WIDTH_IN, body_height / height])
    largest = max((row['plot_total'] for row in rows if row['plot_complete']), default=0)
    ax.set_xlim(0, largest * 1.18 if largest else 1.0)
    ax.set_ylim(positions[-1] + 0.52, -0.52)
    ax.set_yticks(positions, [row['plot_label'] for row in rows])
    ax.tick_params(axis='y', length=0, pad=12, labelsize=ITEM_FONT_SIZE)
    ax.tick_params(axis='x', colors=SECONDARY_TEXT_COLOR, labelsize=NOTE_FONT_SIZE)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, min_n_ticks=3))
    unit = str(settings['unit'])
    value_label = ('Modelled fuel-load density' if settings['output_type'] == 'fuel_density'
                   else 'Expected carbon stock per dwelling' if settings['output_type'] == 'carbon'
                   else 'Expected fuel load per dwelling')
    value_label = settings.get('value_label', value_label)
    ax.set_xlabel(f'{value_label} ({unit})', fontsize=BASE_FONT_SIZE,
                  labelpad=8, color=TEXT_COLOR)
    ax.grid(axis='x', color=GRID_COLOR, linewidth=0.75)
    ax.set_axisbelow(True)
    for side in ('top', 'right', 'left'):
        ax.spines[side].set_visible(False)
    ax.spines['bottom'].set_color(GRID_COLOR)
    count_fields = ['n_fixed', 'n_movable', 'n_fuel']
    count_header = 'n: fixed / movable / fuel'
    if settings['output_type'] == 'fuel_density':
        count_fields.append('n_floor_area')
        count_header += ' / area'
    ax.text(1.035, 1.025, count_header, transform=ax.transAxes,
            ha='left', va='bottom', fontsize=NOTE_FONT_SIZE,
            color=SECONDARY_TEXT_COLOR, fontweight='bold')

    for position, row in zip(positions, rows):
        if row['settlement_code'] is None:
            ax.axhspan(position - 0.38, position + 0.38, color='#F0F2F5', zorder=0)
        if row['plot_complete']:
            left = 0.0
            for value, colour in zip(row['plot_values'], colours):
                ax.barh(position, value, left=left, height=0.36,
                        color=colour, edgecolor='none', zorder=3)
                left += value
            ax.annotate(_quantity_text(row['plot_total']), (row['plot_total'], position),
                        xytext=(5, 0), textcoords='offset points', va='center',
                        fontsize=VALUE_FONT_SIZE, fontweight='bold', color=palette['mean'])
        else:
            ax.annotate('Estimate unavailable: incomplete inputs', (0, position),
                        xytext=(5, 0), textcoords='offset points', va='center',
                        fontsize=NOTE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)
        counts = []
        for field in count_fields:
            count = row.get(field)
            if count is None:
                counts.append('—')
            elif (not isinstance(count, (int, float)) or not math.isfinite(count)
                  or count < 0 or int(count) != count):
                plt.close(fig)
                raise ValueError(f'{row["plot_label"]}: invalid {field}.')
            else:
                counts.append(str(int(count)))
        ax.text(1.035, position, ' / '.join(counts), transform=ax.get_yaxis_transform(),
                ha='left', va='center', fontsize=VALUE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)
    if settings['output_type'] == 'fuel_density':
        note = ('Category contributions use the same settlement mean positive floor area. '
                'Totals describe a representative dwelling.\n'
                'n shows the separate fixed, movable, stored-fuel and floor-area populations.')
    else:
        note = ('Expected values include valid absence zeros; category populations remain separate.\n'
                'n shows fixed, movable and stored-fuel populations. The pooled row uses pooled survey inputs.')
    note = settings.get('note', note)
    fig.text(0.045, 0.16 / height, note, ha='left', va='bottom',
             color=SECONDARY_TEXT_COLOR, fontsize=NOTE_FONT_SIZE)
    return _finish_figure(fig, str(settings['name']), title, output_dir,
                          close_after_save=close_after_save)


def _create_emission_scenarios_figure(settings: dict, output_dir: Path | None, *,
                                      close_after_save: bool = False) -> GeneratedPlot:
    """Draw separate scenario bars, without borrowing quartile/error-bar marks."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import MaxNLocator

    series = list(settings['series'])
    palette = PLOT_PALETTES['emissions']
    colours = palette['scenarios']
    if len(series) != 3:
        raise ValueError('Emission sensitivity plots require lower, central and upper scenarios.')
    rows = []
    seen = set()
    for original in settings['rows']:
        row = dict(original)
        group = row['settlement_code']
        if group in seen:
            raise ValueError(f'Duplicate emission scenario plot group: {group!r}.')
        seen.add(group)
        row['plot_label'] = textwrap.fill(str(row['label']), width=ITEM_LABEL_WRAP,
                                          break_long_words=False, break_on_hyphens=False)
        row['values'] = [_number(row.get(s['column']), s['column'], row['label']) for s in series]
        rows.append(row)
    if not rows:
        raise ValueError('Emission sensitivity plot has no prepared rows.')
    rows = ([r for r in rows if r['settlement_code'] is not None]
            + [r for r in rows if r['settlement_code'] is None])
    positions = [i + (0.45 if r['settlement_code'] is None and i else 0)
                 for i, r in enumerate(rows)]
    header_height, footer_height, row_height = 1.3, 1.35, 0.85
    body_height = (len(rows) + (0.45 if len(rows) > 1 and None in seen else 0)) * row_height
    height = header_height + body_height + footer_height
    fig = plt.figure(figsize=(FIGURE_WIDTH_IN, height), facecolor='white')
    title = settings['title']
    fig.text(0.045, 1 - 0.25 / height, title, fontsize=TITLE_FONT_SIZE,
             color=TEXT_COLOR, fontweight='bold', ha='left', va='top')
    fig.legend(handles=[Patch(facecolor=c, edgecolor='none') for c in colours],
               labels=[s['label'] + ' scenario' for s in series],
               loc='upper left', bbox_to_anchor=(0.045, 1 - 0.66 / height),
               ncol=3, frameon=False, fontsize=BASE_FONT_SIZE,
               borderaxespad=0, columnspacing=1.8)
    plot_width = FIGURE_WIDTH_IN - LEFT_MARGIN_IN - 1.25
    ax = fig.add_axes([LEFT_MARGIN_IN / FIGURE_WIDTH_IN, footer_height / height,
                       plot_width / FIGURE_WIDTH_IN, body_height / height])
    maximum = max((v for row in rows for v in row['values'] if v is not None), default=0)
    ax.set_xlim(0, maximum * 1.15 if maximum > 0 else 1.0)
    ax.set_ylim(positions[-1] + 0.52, -0.52)
    ax.set_yticks(positions, [row['plot_label'] for row in rows])
    ax.tick_params(axis='y', length=0, pad=12, labelsize=ITEM_FONT_SIZE)
    ax.tick_params(axis='x', colors=SECONDARY_TEXT_COLOR, labelsize=NOTE_FONT_SIZE)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, min_n_ticks=3))
    ax.set_xlabel(f"Expected total CO2 per dwelling ({settings['unit']})",
                  fontsize=BASE_FONT_SIZE, color=TEXT_COLOR, labelpad=8)
    ax.grid(axis='x', color=GRID_COLOR, linewidth=0.75)
    ax.set_axisbelow(True)
    for side in ('top', 'right', 'left'):
        ax.spines[side].set_visible(False)
    ax.spines['bottom'].set_color(GRID_COLOR)
    for position, row in zip(positions, rows):
        if row['settlement_code'] is None:
            ax.axhspan(position - 0.42, position + 0.42, color='#F0F2F5', zorder=0)
        for value, offset, colour in zip(row['values'], (-0.25, 0.0, 0.25), colours):
            y = position + offset
            if value is None:
                ax.annotate('Unavailable', (0, y), xytext=(5, 0),
                            textcoords='offset points', va='center', fontsize=NOTE_FONT_SIZE,
                            color=SECONDARY_TEXT_COLOR)
            else:
                ax.barh(y, value, height=0.20, color=colour, edgecolor='none', zorder=3)
                ax.annotate(_quantity_text(value), (value, y), xytext=(5, 0),
                            textcoords='offset points', va='center', fontsize=VALUE_FONT_SIZE,
                            color=palette['mean'])
    note = ('Three parameter sensitivity scenarios; not quartiles or confidence intervals.\n'
            'Each bar is a mean over eligible dwellings, including valid absence zeros. '
            'See the workbook for assumptions.\n'
            'The pooled row uses pooled inventory inputs and is not added to settlement rows.')
    fig.text(0.045, 0.16 / height, note, ha='left', va='bottom',
             color=SECONDARY_TEXT_COLOR, fontsize=NOTE_FONT_SIZE)
    return _finish_figure(fig, str(settings['name']), title, output_dir,
                          close_after_save=close_after_save)


def _create_emission_inventory_comparison_figure(
        settings: dict, output_dir: Path | None, *,
        close_after_save: bool = False) -> GeneratedPlot:
    """Compare stored pooled category means and their whole-dwelling total.

    The two carbon origins share one stacked bar. Bar-end annotations use the
    stored combined value; addition only positions rectangles and checks that
    their lengths agree with that value. Unknown contributions suppress the
    entire row rather than presenting a partial stack as a complete estimate.
    """
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    from matplotlib.ticker import MaxNLocator

    segments = list(settings['segments'])
    if tuple(segment['palette'] for segment in segments) != (
            'emissions_biogenic', 'emissions_fossil'):
        raise ValueError('Inventory emission comparison requires biogenic then fossil series.')
    colours = [PLOT_PALETTES[segment['palette']]['mean'] for segment in segments]
    total_colour = PLOT_PALETTES['emissions']['mean']
    sample_fields = {
        'item_fixed': 'n_fixed', 'item_movable': 'n_movable', 'item_fuel': 'n_fuel',
    }
    rows, seen = [], set()
    for original in settings['rows']:
        row = dict(original)
        scope = row['inventory_scope']
        if scope not in (*CATEGORY_ORDER, 'whole_dwelling') or scope in seen:
            raise ValueError(f'Invalid or duplicate inventory comparison scope: {scope!r}.')
        seen.add(scope)
        if row.get('settlement_code') is not None:
            raise ValueError('Inventory emission comparison requires pooled settlement rows.')
        if row.get('scenario', 'central') != 'central':
            raise ValueError('Inventory emission comparison requires the central scenario.')
        label = str(row['label'])
        row['plot_label'] = textwrap.fill(label, width=ITEM_LABEL_WRAP,
                                          break_long_words=False, break_on_hyphens=False)
        row['plot_values'] = tuple(_number(row.get(segment['column']), segment['column'], label)
                                   for segment in segments)
        row['plot_total'] = _number(row.get(settings['total_column']), settings['total_column'], label)
        row['plot_complete'] = (row['plot_total'] is not None
                                and all(value is not None for value in row['plot_values']))
        if row['plot_complete'] and not math.isclose(
                math.fsum(row['plot_values']), row['plot_total'], rel_tol=1e-8, abs_tol=1e-8):
            raise ValueError(f'{label}: plotted carbon origins disagree with the stored total.')
        fields = (tuple(sample_fields.values()) if scope == 'whole_dwelling'
                  else (sample_fields[scope],))
        counts = []
        for field in fields:
            count = row.get(field)
            if count is None:
                counts.append('—')
            elif (not isinstance(count, (int, float)) or not math.isfinite(count)
                  or count < 0 or int(count) != count):
                raise ValueError(f'{label}: invalid {field}.')
            else:
                counts.append(str(int(count)))
        row['plot_counts'] = ' / '.join(counts)
        rows.append(row)
    if seen != set((*CATEGORY_ORDER, 'whole_dwelling')):
        raise ValueError('Inventory emission comparison requires three categories and a dwelling total.')

    positions, gap = [], 0.0
    for index, row in enumerate(rows):
        if row['inventory_scope'] == 'whole_dwelling' and index:
            gap += 0.45
        positions.append(index + gap)
    header_height, footer_height, row_height = 1.65, 1.35, 0.62
    body_height = (len(rows) + gap) * row_height
    height = header_height + body_height + footer_height
    fig = plt.figure(figsize=(FIGURE_WIDTH_IN, height), facecolor='white')
    title = str(settings['title'])
    fig.text(0.045, 1 - 0.25 / height, title, fontsize=TITLE_FONT_SIZE,
             color=TEXT_COLOR, fontweight='bold', ha='left', va='top')
    fig.text(0.045, 1 - 0.65 / height, str(settings['subtitle']), fontsize=PANEL_FONT_SIZE,
             color=SECONDARY_TEXT_COLOR, ha='left', va='top')
    fig.legend(handles=[Patch(facecolor=colour, edgecolor='none') for colour in colours],
               labels=[segment['label'] for segment in segments], loc='upper left',
               bbox_to_anchor=(0.045, 1 - 1.00 / height), ncol=len(segments),
               frameon=False, fontsize=BASE_FONT_SIZE, handlelength=2.5,
               borderaxespad=0, columnspacing=1.8)
    plot_width = FIGURE_WIDTH_IN - LEFT_MARGIN_IN - RIGHT_MARGIN_IN
    ax = fig.add_axes([LEFT_MARGIN_IN / FIGURE_WIDTH_IN, footer_height / height,
                       plot_width / FIGURE_WIDTH_IN, body_height / height])
    largest = max((row['plot_total'] for row in rows if row['plot_complete']), default=0)
    ax.set_xlim(0, largest * 1.18 if largest else 1.0)
    ax.set_ylim(positions[-1] + 0.55, -0.55)
    ax.set_yticks(positions, [row['plot_label'] for row in rows])
    ax.tick_params(axis='y', length=0, pad=12, labelsize=ITEM_FONT_SIZE)
    ax.tick_params(axis='x', colors=SECONDARY_TEXT_COLOR, labelsize=NOTE_FONT_SIZE)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, min_n_ticks=3))
    ax.set_xlabel(f"Expected CO2 emissions per dwelling ({settings['unit']})",
                  fontsize=BASE_FONT_SIZE, labelpad=8, color=TEXT_COLOR)
    ax.grid(axis='x', color=GRID_COLOR, linewidth=0.75)
    ax.set_axisbelow(True)
    for side in ('top', 'right', 'left'):
        ax.spines[side].set_visible(False)
    ax.spines['bottom'].set_color(GRID_COLOR)
    ax.text(1.035, 1.025, 'Eligible dwellings (n)', transform=ax.transAxes,
            ha='left', va='bottom', fontsize=NOTE_FONT_SIZE,
            color=SECONDARY_TEXT_COLOR, fontweight='bold')
    for position, row, tick_label in zip(positions, rows, ax.get_yticklabels()):
        is_total = row['inventory_scope'] == 'whole_dwelling'
        if is_total:
            ax.axhspan(position - 0.43, position + 0.43, color='#F0F2F5', zorder=0)
            tick_label.set_fontweight('bold')
        if row['plot_complete']:
            left = 0.0
            for value, colour in zip(row['plot_values'], colours):
                ax.barh(position, value, left=left, height=0.42,
                        color=colour, edgecolor='none', zorder=3)
                left += value
            ax.annotate(_quantity_text(row['plot_total']), (row['plot_total'], position),
                        xytext=(5, 0), textcoords='offset points', va='center',
                        fontsize=VALUE_FONT_SIZE, fontweight='bold', color=total_colour)
        else:
            ax.annotate('Estimate unavailable: incomplete inputs', (0, position),
                        xytext=(5, 0), textcoords='offset points', va='center',
                        fontsize=NOTE_FONT_SIZE, color=SECONDARY_TEXT_COLOR)
        count_text = (row['plot_counts'] + '\nfixed / movable / fuel' if is_total
                      else row['plot_counts'])
        ax.text(1.035, position, count_text, transform=ax.get_yaxis_transform(),
                ha='left', va='center', fontsize=VALUE_FONT_SIZE,
                color=SECONDARY_TEXT_COLOR, linespacing=1.35)
    note = settings.get('note', (
        'Central-scenario means include valid absence zeros. Categories use their separate eligible populations.\n'
        'Total combines the three category means; n lists fixed / movable / fuel populations separately.\n'
        'All settlements pooled uses pooled survey inputs, not an unweighted average of settlement means.'
    ))
    fig.text(0.045, 0.16 / height, note, ha='left', va='bottom',
             color=SECONDARY_TEXT_COLOR, fontsize=NOTE_FONT_SIZE)
    return _finish_figure(fig, str(settings['name']), title, output_dir,
                          close_after_save=close_after_save)


def create_report_plots(result: Any, *, output_dir: str | Path | None = None,
                        close_after_save: bool = False) -> list[GeneratedPlot]:
    """Draw selected report stages and optionally save PNG/PDF figure pairs.

    Existing item quantities keep their original presentation and folder.
    Other plot definitions come from report tables, allowing each output type
    to use a separate folder and clearly named figures. Export-only calls may
    close each saved figure immediately; display calls retain figure objects.
    A table can supply additional plot definitions without adding workbook
    tables or repeating any statistical calculations.
    No plotting backend is selected here and this function never calls show().
    """
    try:
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError('Plot output requires matplotlib in the active Python environment.') from exc
    tables = list(result.tables)
    output_root = Path(output_dir) if output_dir is not None else None
    plots = []
    with plt.rc_context({'font.family': FONT_FAMILY, 'font.size': BASE_FONT_SIZE,
                         'text.color': TEXT_COLOR, 'axes.labelcolor': TEXT_COLOR,
                         'xtick.color': SECONDARY_TEXT_COLOR, 'ytick.color': TEXT_COLOR,
                         'pdf.fonttype': 42, 'ps.fonttype': 42}):
        for table in tables:
            if str(table.name) == 'inventory_item_summary':
                rows = _prepared_rows(table)
                destination = output_root / 'item_quantities' if output_root is not None else None
                for category in CATEGORY_ORDER:
                    selected = [row for row in rows if row['item_category'] == category]
                    if selected:
                        plots.append(_create_category_figure(
                            category, selected, destination, close_after_save=close_after_save))
                continue
            settings = getattr(table, 'plot_settings', None) or {}
            if not settings:
                continue
            additional = settings.get('additional_plots', [])
            if not isinstance(additional, (list, tuple)) or any(
                    not isinstance(definition, dict) for definition in additional):
                raise ValueError('Additional report plots must be a list of plot definitions.')
            for settings in (settings, *additional):
                destination = output_root / settings['folder'] if output_root is not None else None
                if settings['kind'] == 'item_distribution':
                    for metric in settings['metrics']:
                        rows = _prepared_rows(table, metric)
                        for category in CATEGORY_ORDER:
                            selected = [row for row in rows if row['item_category'] == category]
                            if selected:
                                plots.append(_create_category_figure(
                                    category, selected, destination, metric=metric,
                                    output_type=settings['output_type'], close_after_save=close_after_save))
                elif settings['kind'] == 'emission_item_distribution':
                    total_metric = settings['total_metric']
                    totals = _prepared_rows(table, total_metric)
                    origins = _prepared_emission_origin_rows(table, settings)
                    for category in CATEGORY_ORDER:
                        total_rows = [row for row in totals if row['item_category'] == category]
                        origin_rows = [row for row in origins if row['item_category'] == category]
                        if total_rows:
                            plots.append(_create_category_figure(
                                category, total_rows, destination, metric=total_metric,
                                output_type=settings['output_type'], close_after_save=close_after_save))
                            plots.append(_create_emission_origins_figure(
                                category, origin_rows, settings, destination,
                                close_after_save=close_after_save))
                elif settings['kind'] == 'stacked_inventory':
                    plots.append(_create_stacked_figure(
                        settings, destination, close_after_save=close_after_save))
                elif settings['kind'] == 'emission_scenarios':
                    plots.append(_create_emission_scenarios_figure(
                        settings, destination, close_after_save=close_after_save))
                elif settings['kind'] == 'emission_inventory_comparison':
                    plots.append(_create_emission_inventory_comparison_figure(
                        settings, destination, close_after_save=close_after_save))
                else:
                    raise ValueError(f'Unsupported report plot kind: {settings["kind"]!r}.')
    if not plots:
        raise ValueError('No plotting tables are available for the selected report stages.')
    return plots
