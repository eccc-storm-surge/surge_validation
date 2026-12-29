r"""
Plot maps of points (scatter) with gamma^2 and \sigma_{\varepsilon} as colors
"""
import logging
from itertools import cycle
from pathlib import Path

import cartopy
import pandas as pd
import numpy as np
import matplotlib as mpl
import matplotlib.lines
import matplotlib.text
from matplotlib.backends.backend_agg import RendererAgg
from matplotlib.colors import BoundaryNorm
from matplotlib.gridspec import GridSpec
from mpl_toolkits.axes_grid1 import make_axes_locatable
from typing import List
import typing

from surge_validation import io_manager
import matplotlib.pyplot as plt
import cartopy.crs as ccrs

from surge_validation.config import default_params
import warnings

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


SCORE_IDS = ["gamma2", "sigma", "rmse", "mePmO"]

# shared marker/basemap styling for every score map: larger translucent points
# so stacked stations stay visible, over gray land instead of coastlines
SCORE_MAP_MARKER_SIZE = 15
SCORE_MAP_ALPHA = 0.7
SCORE_MAP_LAND_COLOR = "#d9d9d9"
SCORE_MAP_EDGE_COLOR = "none"
# maps are written as raster now, so the figure dpi is what decides their sharpness
SCORE_MAP_DPI = 150
# the score maps are up to 30 inches wide, where the 10 pt defaults read as tiny
SCORE_MAP_FONT_SIZE = 15
# matplotlib ignores fontweight inside mathtext, so the score values stay
# regular; the labels, which matter more, all go bold
SCORE_MAP_FONT_WEIGHT = "bold"
# legend handles are drawn thicker than the curves, whose hues are close
SCORE_LEGEND_LINEWIDTH = 3
SCORE_MAP_ABS_COLORMAP = "Oranges"
SCORE_MAP_DIFF_COLORMAP = "seismic"
# ME(P-O) is signed, so its absolute panels need a diverging ramp as well
SCORE_MAP_COLORMAPS = {"mePmO": "bwr"}


SCORE_LABELS = {
    "gamma2": r"\gamma^2",
    "sigma": r"\sigma_{{\varepsilon}}",
    "mePmO": r"ME(P-O)",
    "rmse": r"RMSE",
    "annual_min": r"E_{\mathrm{min}}",
    "annual_max": r"E_{\mathrm{max}}",
}

SCORE_UNITS = {
    "gamma2": r"-",
    "sigma": r"m",
    "rmse": r"m",
    "mePmO": r"m",
    "annual_min": r"m",
    "annual_max": r"m",
}


SCORE_LINE_LIMITS = {
    "rmse": (0.0, 1.0),
    "gamma2": (-1.0, 1.0),
    "sigma": (-1.0, 1.0),
    "mePmO": (-1.0, 1.0),
    "annual_min": (-1.0, 1.0),
    "annual_max": (-1.0, 1.0),
}


def _score_line_limits(score_id, plot_params, is_difference):
    key = f"{score_id}_diff" if is_difference else score_id
    configured_limits = plot_params.get("score_line_limits", {})
    if key in configured_limits:
        return configured_limits[key]
    if is_difference:
        return configured_limits.get(f"{score_id}_diff", SCORE_LINE_LIMITS.get(score_id))
    absolute_limits = SCORE_LINE_LIMITS.get(score_id)
    if absolute_limits is None:
        return None
    lower, upper = absolute_limits
    return configured_limits.get(score_id, (min(0.0, lower), max(0.0, upper)))


def _add_map_land(ax, plot_params):
    """Fill the landmasses instead of drawing coastlines and lake outlines.

    Gray land keeps coastal markers readable and leaves no black outline to
    compete with them; ``score_map_land_color`` overrides the shade.
    """
    ax.add_feature(cartopy.feature.NaturalEarthFeature(
        "physical", "land", "10m",
        facecolor=plot_params.get("score_map_land_color", SCORE_MAP_LAND_COLOR),
        edgecolor="none"))


def _score_scatter_kwargs(plot_params):
    """Marker kwargs shared by the score maps and the best-model map."""
    return {
        "edgecolors": plot_params.get("score_map_edge_color", SCORE_MAP_EDGE_COLOR),
        "linewidths": plot_params.get("score_map_edge_width", 0.0),
        # translucent markers show where several stations share a pixel, which
        # an outline alone would hide
        "alpha": plot_params.get("score_map_alpha", SCORE_MAP_ALPHA),
        "s": plot_params.get("score_map_marker_size", SCORE_MAP_MARKER_SIZE),
    }


def get_stid_to_coord_mapping(data_path) -> pd.DataFrame:

    ve_save = None
    for sep in [r"\s+", ","]:
        try:
            df_meta = pd.read_csv(data_path, header=None, sep=sep,
                                usecols=(io_manager.INFILE_STID_INDEX,
                                        io_manager.INFILE_LAT_INDEX,
                                        io_manager.INFILE_LON_INDEX),
                                converters={1: str}
                                )  # the file contains the station id lat and lon
            ve_save = None
            break
        except ValueError as ve:
            ve_save = ve

    if ve_save is not None:
        raise ve_save
    
    column_name_map = {
        io_manager.INFILE_STID_INDEX: io_manager.STID_COL_NAME,
        io_manager.INFILE_LAT_INDEX: io_manager.LAT_COL_NAME,
        io_manager.INFILE_LON_INDEX: io_manager.LON_COL_NAME
    }

    # group by station id the coordinates
    # df_meta = df_meta.groupby(df_meta[io_manager.STID_COL_NAME]).mean()

    df_meta.rename(column_name_map, axis="columns", inplace=True)
    df_meta.drop_duplicates(subset=[io_manager.STID_COL_NAME], inplace=True)
    df_meta.set_index(io_manager.STID_COL_NAME, inplace=True)
    logger.debug("\n%s\n", df_meta.head())
    return df_meta


def _score_map_station_ids(station_info, station_to_scores):
    station_ids = station_info.index.intersection(station_to_scores, sort=False)
    return station_info.loc[station_ids].sort_values(
        io_manager.LAT_COL_NAME, kind="stable"
    ).index


def _map_title_label(label, prefix="", suffix=""):
    name, separator, qualifier = label.rpartition(" (")
    if separator and qualifier.endswith(")"):
        return f"{prefix}{name}{suffix}\n({qualifier}"
    return f"{prefix}{label}{suffix}"


def _scale_map_fonts(fig, plot_params):
    """Enlarge and bolden the text of a map figure.

    The score maps run to 30 inches wide, where matplotlib's 10 pt defaults are
    too small to read; ``score_map_fontsize`` was accepted but never applied.
    Bold costs no horizontal room, unlike size, which ``_fit_map_titles`` and
    ``_fit_legends`` then have to claw back.
    """
    scale = plot_params.get("score_map_fontsize", SCORE_MAP_FONT_SIZE) / mpl.rcParams["font.size"]
    weight = plot_params.get("score_map_font_weight", SCORE_MAP_FONT_WEIGHT)
    for text in fig.findobj(matplotlib.text.Text):
        if scale != 1:
            text.set_fontsize(text.get_fontsize() * scale)
        if weight:
            text.set_fontweight(weight)


def _map_colormap(score_id, is_difference):
    """Diverging ramp for signed scores, sequential one for magnitudes."""
    if is_difference:
        return SCORE_MAP_DIFF_COLORMAP
    return SCORE_MAP_COLORMAPS.get(score_id, SCORE_MAP_ABS_COLORMAP)


def _is_diverging(score_id, is_difference):
    return is_difference or score_id in SCORE_MAP_COLORMAPS


def _clevs_for(score_id, clevs, is_difference):
    """Colour levels for a panel, centred on zero whenever the ramp diverges.

    ``score_clevs["mePmO"]`` runs from -0.255 to +0.245, which would give a
    slightly wider blue half than red half for the same magnitude.
    """
    if not _is_diverging(score_id, is_difference):
        return clevs
    limit = max(abs(float(clevs[0])), abs(float(clevs[-1])))
    return np.linspace(-limit, limit, len(clevs))


def _fit_map_titles(fig, axes):
    """Shrink map titles to fit their columns, at one size for the whole figure.

    Each title was previously shrunk by its own overflow ratio, so a long model
    name came out visibly smaller than a short one beside it and the row read
    as though the figures had been assembled from two sources. Every title now
    takes the smallest size any of them needed.
    """
    renderer = RendererAgg(int(fig.bbox.width), int(fig.bbox.height), fig.dpi)
    sizes = []
    for ax in axes:
        title = ax.title
        if not title.get_text():
            continue
        title_box = title.get_window_extent(renderer)
        cell = ax.get_subplotspec().get_position(fig)
        left, right = fig.transFigure.transform([(cell.x0, 0), (cell.x1, 0)])[:, 0]
        center = (title_box.x0 + title_box.x1) / 2
        available_width = 1.8 * min(center - left, right - center)
        size = title.get_fontsize()
        if title_box.width > available_width > 0:
            size = size * available_width / title_box.width
        sizes.append((title, size))

    if not sizes:
        return
    common = min(size for _, size in sizes)
    for title, _ in sizes:
        title.set_fontsize(common)


def _thicker_legend_handles(handles, linewidth):
    """Legend handles at ``linewidth``, whatever the plotted lines are.

    The curves are drawn thin so that stacked stations stay visible, which makes
    the legend swatches just as thin and the hues impossible to tell apart.
    """
    out = []
    for handle in handles:
        out.append(matplotlib.lines.Line2D([], [], color=handle.get_color(),
                                           linestyle=handle.get_linestyle(),
                                           linewidth=linewidth))
    return out


def _fit_legends(fig, legend_axes, min_fontsize=6.0):
    """Shrink legends to fit their columns, at one size for the whole figure.

    ``bbox_inches="tight"`` grows the canvas but never moves artists, so a legend
    that overflows its column is painted over by the neighbouring panel. Long
    model names would otherwise silently swallow the map or the pie.

    Every legend is fitted to its own column, but they are all then set to the
    smallest size any of them needed: a pie legend at 7 pt beside a panel legend
    at 12 pt reads as two figures stitched together.
    """
    renderer = RendererAgg(int(fig.bbox.width), int(fig.bbox.height), fig.dpi)
    fitted = []
    for ax in legend_axes:
        legend = ax.get_legend()
        if legend is None or not legend.get_texts():
            continue
        cell = ax.get_subplotspec().get_position(fig)
        available = (cell.x1 - cell.x0) * fig.bbox.width
        size = max(text.get_fontsize() for text in legend.texts)
        for _ in range(10):
            for text in legend.texts:
                text.set_fontsize(size)
            width = legend.get_window_extent(renderer).width
            if not np.isfinite(width) or width <= available:
                break
            size = max(size * available / width, min_fontsize)
        fitted.append((ax, legend, available, size))

    if not fitted:
        return
    common = min(size for _, _, _, size in fitted)
    for ax, legend, available, _ in fitted:
        for text in legend.texts:
            text.set_fontsize(common)
        if legend.get_window_extent(renderer).width > available:
            warnings.warn(f"The legend of {type(ax).__name__} needs more than "
                          f"{available:.0f} px even at {common:.1f} pt; widen its column "
                          f"or shorten the labels")


PROJECT_ROOT = Path(__file__).resolve().parents[5]


def _reference_line_station_ids(stids, order_file):
    if order_file is None:
        return list(stids)

    # Relative paths are relative to the project root
    order_file = PROJECT_ROOT / order_file
    order = pd.read_csv(order_file, dtype={"station_id": str}, keep_default_na=False)
    if "station_id" not in order:
        raise ValueError(f"Station order file {order_file} must have a station_id column")
    ids = order["station_id"].str.strip()
    if (ids == "").any() or ids.duplicated().any():
        raise ValueError(f"Station order file {order_file} contains empty or duplicate station IDs")
    missing = set(stids) - set(ids)
    if missing:
        raise ValueError(f"Station order file {order_file} is missing {len(missing)} plotted station(s): "
                         + ", ".join(sorted(missing)))
    plotted = set(stids)
    return [stid for stid in ids if stid in plotted]


def plot_score_maps(station_to_scores, 
                    mod_labels, 
                    data_paths,
                    img_dir: Path, map_label="",
                    score_ids: List[str] | None = None,
                    plot_params=None):
    """
    Args:
        station_to_scores: 
        score_ids: list of scores to plot
    """

    if score_ids is None:
        score_ids = SCORE_IDS[:2]


    if plot_params is None:
        plot_params = {}

    score_clevs = {**default_params.score_clevs, **plot_params.get("score_map_clevs", {})}

    img_dir.mkdir(exist_ok=True, )

    station_info_list = [get_stid_to_coord_mapping(data_path=data_paths[mod_label]) for mod_label in mod_labels]
    station_info = pd.concat(station_info_list, axis=1, join="inner")

    # remove duplicated columns
    station_info = station_info.loc[:, ~station_info.columns.duplicated()]



    projection = plot_params.get("score_map_projection", ccrs.PlateCarree())

    only_one_model_label = len(set(mod_labels)) == 1

    gs = GridSpec(len(score_ids), len(set(mod_labels)) + (1 - int(only_one_model_label)),
                  hspace=0.1, wspace=0.2)

    if "score_map_figsize" not in plot_params:
        fig_width = 16
        if only_one_model_label:
            fig_width = 6

        figsize = (fig_width, 6)
    else:
        figsize = plot_params["score_map_figsize"]

    dpi = plot_params.get("score_map_dpi", SCORE_MAP_DPI)

    fig = plt.figure(figsize=figsize, dpi=dpi)
    map_axes = []

    val_mean = None

    labels = mod_labels if only_one_model_label else mod_labels + \
                                                     [r"$\Delta$" + f"[{mod_labels[1]} -\n  {mod_labels[0]}]"]

    # station coords
    coords_x = []
    coords_y = []


    label_to_scores = {}
    label_to_counts = {}
    for stid in _score_map_station_ids(station_info, station_to_scores):

        # if stid not in station_to_scores or station_to_scores[stid] is None:
        #     logger.info(f"Stats were not calculated for {stid} , not mapping it.")
        #     continue

        lat, lon = [station_info.loc[stid, cn] for cn in [io_manager.LAT_COL_NAME, io_manager.LON_COL_NAME]]

        x, y = projection.transform_point(lon, lat, ccrs.PlateCarree())

        coords_x.append(x)
        coords_y.append(y)

        for label in station_to_scores[stid]:
            if label not in label_to_scores:
                label_to_scores[label] = {score_id: [] for score_id in score_ids}
                label_to_counts[label] = {score_id: [] for score_id in score_ids}

            for score_id in score_ids:
                label_to_scores[label][score_id].append(station_to_scores[stid][label][score_id])
                label_to_counts[label][score_id].append(station_to_scores[stid][label]["count"])

    # 
    if len(label_to_scores) == 0:
        warnings.warn(f"no scores to plot a map, skipping: \n {station_to_scores = }")
        return

    
    # create grid of axes
    for i, score_id in enumerate(score_ids):
        for j, mod_label in enumerate(labels):

            
            if j < len(mod_labels):
                vals = np.array(label_to_scores[mod_label][score_id])
                counts = np.array(label_to_counts[mod_label][score_id])
            else:
                vals = np.array(label_to_scores[mod_labels[1]][score_id]) - \
                       np.array(label_to_scores[mod_labels[0]][score_id])
                counts = np.array(label_to_counts[mod_labels[1]][score_id])

            val_mean = (vals * counts).sum() / counts.sum()

            # plotting values
            ax = fig.add_subplot(gs[i, j], projection=projection)
            map_axes.append(ax)

            if j < len(mod_labels):
                clevs = _clevs_for(score_id, score_clevs[score_id], is_difference=False)
                cmap = mpl.colormaps.get_cmap(
                    _map_colormap(score_id, is_difference=False)).resampled(len(clevs) - 1)
                # a zero-centred scale can be exceeded either side of zero, so
                # both ends need an arrow; a magnitude only needs the top one
                extend = "both" if clevs[0] < 0 else "max"
            else:
                extend = "both"
                clevs = _clevs_for(score_id, score_clevs[f"{score_id}_diff"], is_difference=True)
                cmap = mpl.colormaps.get_cmap(
                    SCORE_MAP_DIFF_COLORMAP).resampled(len(clevs) - 1)

            norm = BoundaryNorm(clevs, cmap.N)

            assert len(coords_x) == len(vals)

            img = ax.scatter(coords_x, coords_y, c=vals,
                             cmap=cmap,
                             norm=norm,
                             **_score_scatter_kwargs(plot_params),
                             zorder=10)

            # an axes on the right side of ax, 5% of its width, 0.05 inch away
            divider = make_axes_locatable(ax)
            cb_position = plot_params.get("score_map_colorbar_position", "right")
            cax = divider.append_axes(cb_position,
                                      size=plot_params.get("score_map_colorbar_fraction", "5%"),
                                      pad=0.05,
                                      axes_class=plt.Axes)

            orientation = "horizontal" if cb_position in ["top", "bottom"] else "vertical"

            # every panel carries its own scale, so nobody has to guess which
            # column a colorbar belongs to
            cb = plt.colorbar(img, cax=cax, extend=extend, orientation=orientation)

            if j == len(mod_labels):

                ax.text(1.02, 1, fr"$\Delta_{{\rm min}}$={vals.min():.2e}" + "\n" + fr"$\Delta_{{\rm max}}$={vals.max():.2e}", 
                        ha="left", va="bottom", transform=ax.transAxes)
                
                cb_axis = cb.ax.xaxis if orientation == "horizontal" else cb.ax.yaxis
                ha = "right" if orientation == "horizontal" else "left"
    
                # make sure all the ticks are shown
                cb_axis.set_ticks(cb_axis.get_ticklocs())

                fig.canvas.draw()

                tick_labels = [item for item in cb_axis.get_ticklabels()]
                top_lab = "NEW: better" if score_id not in ["mePmO", ] else "NEW-REF < 0"
                tick_labels[0].set_text(top_lab)
                tick_labels[0].set_color(cmap(0.0))

                bot_lab = "REF: better" if score_id not in ["mePmO", ] else "NEW-REF > 0"
                tick_labels[-1].set_text(bot_lab)
                tick_labels[-1].set_color(cmap(1.0))

                # print("cb ticklabels: ", tick_labels)

                cb_axis.set_ticklabels(tick_labels, ha=ha)

            if orientation == "horizontal":
                cb.ax.set_ylabel(f"({SCORE_UNITS[score_id]})", rotation="horizontal", ha="right", labelpad=20)
            else:
                cb.ax.set_xlabel(f"({SCORE_UNITS[score_id]})", rotation="horizontal")

            cax.tick_params(axis="x", rotation=45)

            _add_map_land(ax, plot_params)

            # set pannel titles
            if j < len(mod_labels):
                if i == 0:
                    # mark the baseline, so the delta panel's "ref" has an
                    # antecedent; the other panels still name themselves, since
                    # unlike the vs-ref figure they show absolute scores
                    prefix = "ref=" if j == 0 else ""
                    ax.set_title(prefix + _map_title_label(mod_label) + "\n" +
                                 fr"$\overline{{{SCORE_LABELS[score_id]}}} = {val_mean:.3e}$")
                else:
                    ax.set_title(fr"$\overline{{{SCORE_LABELS[score_id]}}} = {val_mean:.3e}$")
            else:
                if i == 0:
                    ax.set_title(fr"$\Delta$[{_map_title_label(mod_labels[1])} - ref]")

            bbox_props = dict(boxstyle="round", fc="w", ec="0.5", alpha=0.9)

            # if j < len(mod_labels):
            #     ax.annotate(f"$\overline{{{score_labels[score_id][1:-1]}}} = {val_mean:.2f}$",
            #                 xy=(0.95, 1),
            #                 xycoords="axes fraction",
            #                 va="top",
            #                 ha="left",
            #                 bbox=bbox_props)

            if j < len(mod_labels):
                ylabel = fr"$\left({SCORE_LABELS[score_id]}\right)$"
                ax.text(0.0, 1, ylabel,
                        va="top",
                        ha="right",
                        transform=ax.transAxes)

            if only_one_model_label:
                logger.info(f"There is only 1 unique model label ({mod_label}), only plotting its scores.")
                break

    _scale_map_fonts(fig, plot_params)
    _fit_map_titles(fig, map_axes)
    img = img_dir / f"map_scores{map_label}_{'-'.join(score_ids)}.png"
    
    # fig.tight_layout()
    fig.savefig(img, bbox_inches="tight", facecolor="white", transparent=False)
    plt.close(fig)


def plot_score_maps_vs_ref(station_to_scores,
                           mod_labels,
                           data_paths,
                           img_dir: Path,
                           ref_label: str | None = None,
                           map_label="",
                           score_ids: List[str] | None = None,
                           plot_params=None,
                           score_clevs=None,
                           allow_missing_scores=False):
    """
    Plot score maps with the reference scores in the first column and, in the
    remaining columns, the differences (label - reference) for the other labels.

    Args:
        station_to_scores: {station_id: {model_label: {score_id: value, "count": n}}}
        mod_labels: labels of the systems to compare
        data_paths: {model_label: path to the data file with station coordinates}
        ref_label: label of the reference system, defaults to the first of mod_labels
        score_ids: list of scores to plot (rows)
    """
    if score_ids is None:
        score_ids = SCORE_IDS[:2]

    if plot_params is None:
        plot_params = {}

    mod_labels = list(dict.fromkeys(mod_labels))
    if ref_label is None:
        ref_label = mod_labels[0]

    if ref_label not in mod_labels:
        raise ValueError(f"Reference label {ref_label!r} is not among the labels: {mod_labels}")

    other_labels = [lbl for lbl in mod_labels if lbl != ref_label]

    img_dir.mkdir(exist_ok=True, parents=True)

    if allow_missing_scores:
        station_info = get_stid_to_coord_mapping(data_paths[mod_labels[0]])
        for lbl in mod_labels[1:]:
            station_info = station_info.combine_first(get_stid_to_coord_mapping(data_paths[lbl]))
    else:
        station_info = pd.concat([get_stid_to_coord_mapping(data_path=data_paths[lbl]) for lbl in mod_labels],
                                 axis=1, join="inner")
        station_info = station_info.loc[:, ~station_info.columns.duplicated()]

    projection = plot_params.get("score_map_projection", ccrs.PlateCarree())

    # only use stations that have scores for all the labels
    stids = [stid for stid in _score_map_station_ids(station_info, station_to_scores)
             if (allow_missing_scores or all(lbl in station_to_scores[stid] for lbl in mod_labels))
             and np.isfinite(station_info.loc[stid, io_manager.LAT_COL_NAME])
             and np.isfinite(station_info.loc[stid, io_manager.LON_COL_NAME])]

    if len(stids) == 0:
        warnings.warn(f"no scores to plot a map, skipping: \n {station_to_scores = }")
        return

    line_stids = _reference_line_station_ids(stids, plot_params.get("b2b_station_order_file"))
    station_positions = {stid: index for index, stid in enumerate(stids)}
    line_order = [station_positions[stid] for stid in line_stids]

    coords = [projection.transform_point(station_info.loc[stid, io_manager.LON_COL_NAME],
                                         station_info.loc[stid, io_manager.LAT_COL_NAME],
                                         ccrs.PlateCarree()) for stid in stids]
    coords_x, coords_y = [c[0] for c in coords], [c[1] for c in coords]

    def get_vals(lbl, score_id):
        return np.array([station_to_scores[stid].get(lbl, {}).get(score_id, np.nan)
                         for stid in stids], dtype=float)

    counts = np.array([station_to_scores[stid].get(ref_label, {}).get("count", 0)
                       for stid in stids], dtype=float)
    if score_clevs is None:
        score_clevs = default_params.score_clevs
    score_clevs = {**score_clevs, **plot_params.get("score_map_clevs", {})}
    ref_clevs = {**score_clevs, **plot_params.get("score_map_ref_clevs", {})}

    column_labels = [ref_label] + other_labels

    if "score_map_figsize" in plot_params:
        figsize = plot_params["score_map_figsize"]
    else:
        figsize = (6 * len(column_labels), 3 * len(score_ids) + 1)

    figsize = (figsize[0], figsize[1] + 2.5 * len(score_ids))
    fig = plt.figure(figsize=figsize, dpi=plot_params.get("score_map_dpi", SCORE_MAP_DPI))
    gs = GridSpec(2 * len(score_ids), len(column_labels),
                  height_ratios=[ratio for _ in score_ids for ratio in (1, 0.7)],
                  hspace=0.55, wspace=0.2)
    map_axes = []
    model_colors = dict(zip(mod_labels, cycle(default_params.get_color_list())))

    for i, score_id in enumerate(score_ids):
        ref_vals = get_vals(ref_label, score_id)

        for j, lbl in enumerate(column_labels):
            is_ref = j == 0
            vals = ref_vals if is_ref else get_vals(lbl, score_id) - ref_vals
            valid = np.isfinite(vals) & np.isfinite(counts) & (counts > 0)
            val_mean = np.average(vals[valid], weights=counts[valid]) if valid.any() else np.nan

            if is_ref:
                clevs = _clevs_for(score_id, ref_clevs[score_id], is_difference=False)
                cmap = mpl.colormaps.get_cmap(
                    _map_colormap(score_id, is_difference=False)).resampled(len(clevs) - 1)
                # a zero-centred scale can be exceeded either side of zero
                extend = "both" if clevs[0] < 0 else "max"
            else:
                clevs = _clevs_for(score_id, score_clevs[f"{score_id}_diff"], is_difference=True)
                cmap = mpl.colormaps.get_cmap(
                    SCORE_MAP_DIFF_COLORMAP).resampled(len(clevs) - 1)
                extend = "both"

            ax = fig.add_subplot(gs[2 * i, j], projection=projection)
            map_axes.append(ax)
            finite = np.isfinite(vals)
            img = ax.scatter(np.asarray(coords_x)[finite], np.asarray(coords_y)[finite],
                             c=vals[finite],
                             cmap=cmap,
                             norm=BoundaryNorm(clevs, cmap.N),
                             **_score_scatter_kwargs(plot_params),
                             zorder=10)

            cb_position = plot_params.get("score_map_colorbar_position", "right")
            cax = make_axes_locatable(ax).append_axes(
                cb_position, size=plot_params.get("score_map_colorbar_fraction", "5%"),
                pad=0.05, axes_class=plt.Axes)
            orientation = "horizontal" if cb_position in ["top", "bottom"] else "vertical"
            cb = plt.colorbar(img, cax=cax, extend=extend, orientation=orientation)
            cb.set_label(f"({SCORE_UNITS[score_id]})")
            cax.tick_params(axis="x", rotation=45)

            _add_map_land(ax, plot_params)

            # the difference panels plot label - ref, so say so in the title
            delta = "" if is_ref else r"\Delta "
            title = fr"$\overline{{{delta}{SCORE_LABELS[score_id]}}} = {val_mean:.3e}$"
            if i == 0:
                label_title = (_map_title_label(lbl, prefix="ref=") if is_ref else
                               _map_title_label(lbl, suffix="-ref"))
                title = label_title + "\n" + title
            ax.set_title(title)

            if is_ref:
                ax.text(0.0, 1, fr"$\left({SCORE_LABELS[score_id]}\right)$",
                        va="top", ha="right", transform=ax.transAxes)

        line_grid = gs[2 * i + 1, :].subgridspec(1, 2, width_ratios=[4, 1], wspace=0.05)
        line_ax = fig.add_subplot(line_grid[0, 0])
        legend_ax = fig.add_subplot(line_grid[0, 1])
        legend_ax.axis("off")
        for lbl in other_labels:
            differences = (get_vals(lbl, score_id) - ref_vals)[line_order]
            differences[~np.isfinite(differences)] = np.nan
            line_ax.plot(np.arange(len(line_stids)), differences, label=lbl,
                         color=model_colors[lbl],
                         linewidth=plot_params.get("score_line_width", 1),
                         alpha=plot_params.get("score_line_alpha", SCORE_MAP_ALPHA))
        line_ax.axhline(0, color="black", linewidth=0.7)
        line_ax.set_xlabel("Station index (0-based)")
        line_ax.set_ylabel(fr"$\Delta {SCORE_LABELS[score_id]}$ ({SCORE_UNITS[score_id]})")
        line_limits = _score_line_limits(score_id, plot_params, is_difference=True)
        if line_limits is not None:
            line_ax.set_ylim(*line_limits)
        line_ax.grid(True, alpha=0.3)
        if other_labels:
            handles, labels = line_ax.get_legend_handles_labels()
            legend_ax.legend(
                _thicker_legend_handles(handles, plot_params.get(
                    "score_legend_linewidth", SCORE_LEGEND_LINEWIDTH)),
                labels, loc="center left")

    _scale_map_fonts(fig, plot_params)
    _fit_map_titles(fig, map_axes)

    out_file = img_dir / f"map_scores_vs_ref{map_label}_{'-'.join(score_ids)}.png"
    fig.savefig(out_file, bbox_inches="tight", facecolor="white", transparent=False)
    plt.close(fig)
    pd.DataFrame({"station_index": np.arange(len(line_stids)), "station_id": line_stids}).to_csv(
        out_file.with_suffix(".stations.csv"), index=False)


def _log_scale_for(values, override=None):
    """Log scale only when every plotted value is strictly positive.

    RMSE and sigma never are, so their station profiles get a log axis; gamma2
    and ME(P-O) do go negative, and a log axis would drop those points silently.
    """
    if override is not None:
        return bool(override)
    finite = np.asarray(values, dtype=float)
    finite = finite[np.isfinite(finite)]
    return bool(finite.size) and bool(np.all(finite > 0))


def _plot_best_model_line_panel(fig, line_grid, station_ids, station_to_scores, mod_labels,
                                colors, score_id, panel_params, plot_params):
    """Add a per-station panel with every model's score, in the map's station order.

    Opt-in through ``plot_params["best_model_line_panel"]`` so the other score
    maps keep their current layout until the layout is settled.

    No legend of its own: the pie legend above already pairs every model with
    its colour, and a second legend for seven models needed twice the width
    available, which dragged the whole figure down to 6 pt. The title row is
    kept so the panel still says what it plots.
    """
    title_ax = fig.add_subplot(line_grid[0, 0])
    title_ax.axis("off")
    title_ax.set_title(panel_params.get("title", fr"${SCORE_LABELS[score_id]}$ by station"))
    line_ax = fig.add_subplot(line_grid[1, 0])
    stids = list(station_ids)
    values_per_model = []
    for index, label in enumerate(mod_labels):
        values = np.array([station_to_scores[stid].get(label, {}).get(score_id, np.nan)
                           for stid in stids], dtype=float)
        values_per_model.append(values)
        line_ax.plot(np.arange(len(stids)), values, label=label,
                     color=colors[index], linewidth=panel_params.get("linewidth", 1),
                     alpha=panel_params.get("alpha", 0.7))
    line_ax.set_xlabel("Station index (0-based)")
    line_ax.set_ylabel(fr"${SCORE_LABELS[score_id]}$ ({SCORE_UNITS[score_id]})")
    line_ax.grid(True, alpha=0.3)
    # RMSE spans two orders of magnitude across stations, so a linear axis
    # crushes the bulk of them into the bottom eighth of the panel and clips
    # the worst ones at the ylim
    if _log_scale_for(values_per_model, panel_params.get("log_scale")):
        line_ax.set_yscale("log")
    else:
        line_limits = _score_line_limits(score_id, plot_params, is_difference=False)
        if line_limits is not None:
            line_ax.set_ylim(*line_limits)
    return [title_ax]


def plot_best_model_maps(station_to_scores, mod_labels, data_paths, img_dir: Path,
                         plot_params=None, score_ids=None):
    """Plot each station's lowest finite error and the fraction won by each model.

    Stations where the best and second-best scores are within 2% of the best score
    are grouped as "No clear best". Stations without coordinates or any finite
    score for the metric are excluded from both the map and its percentages.

    Set ``plot_params["best_model_line_panel"]`` to add a per-station panel below
    the pie and the map with every model's score (see ``_plot_best_model_line_panel``).
    """
    if plot_params is None:
        plot_params = {}
    mod_labels = list(mod_labels)
    if not mod_labels or len(mod_labels) != len(set(mod_labels)):
        raise ValueError("Model labels must be nonempty and unique")

    model_colors = default_params.get_color_list()
    if len(mod_labels) > len(model_colors):
        raise ValueError(f"Only {len(model_colors)} distinct model colors are available")
    no_clear_best_color = "#808080"
    # Reserve gray exclusively for "No clear best", including when a custom
    # model palette contains a gray entry.
    model_colors = [
        color for color in model_colors
        if max(mpl.colors.to_rgb(color)) - min(mpl.colors.to_rgb(color)) >= 0.15
    ]
    if len(mod_labels) > len(model_colors):
        raise ValueError("Not enough non-gray colors are available for the model labels")
    colors = model_colors[:len(mod_labels)] + [no_clear_best_color]
    category_labels = mod_labels + ["No clear best"]

    station_info = None
    for label in mod_labels:
        coords = get_stid_to_coord_mapping(data_paths[label])
        station_info = coords if station_info is None else station_info.combine_first(coords)

    projection = plot_params.get("score_map_projection", ccrs.PlateCarree())
    img_dir.mkdir(exist_ok=True, parents=True)

    if score_ids is None:
        score_ids = ("gamma2", "sigma", "rmse")
    for score_id in score_ids:
        station_ids = []
        winners = []
        for stid in _score_map_station_ids(station_info, station_to_scores):
            lat = station_info.at[stid, io_manager.LAT_COL_NAME]
            lon = station_info.at[stid, io_manager.LON_COL_NAME]
            if not np.isfinite(lat) or not np.isfinite(lon):
                continue
            scores = station_to_scores[stid]
            if scores is None:
                continue
            valid = []
            for index, label in enumerate(mod_labels):
                model_scores = scores.get(label)
                value = model_scores.get(score_id) if model_scores is not None else None
                if value is not None and np.isfinite(value):
                    valid.append((index, value))
            if not valid:
                continue
            ranked = sorted(valid, key=lambda item: item[1])
            minimum = ranked[0][1]
            no_clear_best = False
            if len(ranked) > 1:
                second_best = ranked[1][1]
                relative_difference = (
                    0.0 if second_best == minimum else
                    (abs(second_best - minimum) / minimum if minimum != 0 else np.inf)
                )
                no_clear_best = relative_difference <= 0.02
            station_ids.append(stid)
            winners.append(len(mod_labels) if no_clear_best else ranked[0][0])

        if not winners:
            warnings.warn(f"No stations with coordinates and finite {score_id} scores; skipping best-model map")
            continue

        winners = np.asarray(winners)
        counts = np.bincount(winners, minlength=len(category_labels))
        present = np.flatnonzero(counts)
        line_panel = plot_params.get("best_model_line_panel")
        if isinstance(line_panel, bool):
            line_panel = {} if line_panel else None
        if line_panel is not None:
            line_panel = dict(line_panel)
        fig = plt.figure(figsize=plot_params.get(
            "best_model_figsize", (13, 7) if line_panel is not None else (13, 6)),
            dpi=plot_params.get("score_map_dpi", SCORE_MAP_DPI))
        try:
            if line_panel is None:
                gs = fig.add_gridspec(1, 2, width_ratios=(1, 2.5), wspace=0.15)
                pie_ax = fig.add_subplot(gs[0, 0])
                pie_legend_ax = None
                map_ax = fig.add_subplot(gs[0, 1], projection=projection)
                line_grid = None
            else:
                # the pie legend sits in a strip of its own below the pie and the
                # panel legend above the panel, so neither is painted over by a
                # neighbouring axes (bbox_inches="tight" grows the canvas only)
                gs = fig.add_gridspec(2, 2, width_ratios=line_panel.get(
                    "width_ratios", (1.8, 2.2)),
                    height_ratios=(1, line_panel.get("height_ratio", 0.6)),
                    wspace=0.15, hspace=line_panel.get("hspace", 0.25))
                pie_grid = gs[0, 0].subgridspec(2, 1, height_ratios=line_panel.get(
                    "pie_height_ratios", (1.6, 1)), hspace=0.1)
                pie_ax = fig.add_subplot(pie_grid[0, 0])
                pie_legend_ax = fig.add_subplot(pie_grid[1, 0])
                pie_legend_ax.axis("off")
                map_ax = fig.add_subplot(gs[0, 1], projection=projection)
                line_grid = gs[1, :].subgridspec(2, 1, height_ratios=line_panel.get(
                    "line_height_ratios", (0.3, 1)), hspace=0.1)
            pie_ax.pie(counts[present], colors=[colors[i] for i in present], startangle=90)
            handles = [
                mpl.patches.Patch(color=colors[i],
                                  label=f"{category_labels[i]} ({counts[i]}, {100 * counts[i] / len(winners):.1f}%)")
                for i in range(len(mod_labels))
            ]
            if counts[-1]:
                handles.append(mpl.patches.Patch(
                    color=colors[-1],
                    label=f"No clear best ({counts[-1]}, {100 * counts[-1] / len(winners):.1f}%)"))
            if pie_legend_ax is None:
                pie_ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.05))
            else:
                # more models than fit comfortably in one column: wrap rather
                # than shrink, since this is the only legend in the figure
                pie_legend_ax.legend(handles=handles, loc="center", frameon=False,
                                     ncol=line_panel.get("legend_columns",
                                                         2 if len(mod_labels) > 4 else 1),
                                     fontsize=line_panel.get("legend_fontsize", None))
            pie_ax.set_title(f"Best model at {len(winners)} stations")

            map_ax.set_global()
            _add_map_land(map_ax, plot_params)
            points = station_info.loc[station_ids]
            map_ax.scatter(points[io_manager.LON_COL_NAME], points[io_manager.LAT_COL_NAME],
                           c=[colors[i] for i in winners], transform=ccrs.PlateCarree(),
                           **_score_scatter_kwargs(plot_params), zorder=10)
            map_ax.set_title(fr"Lowest ${SCORE_LABELS[score_id]}$")
            legend_axes = [] if pie_legend_ax is None else [pie_legend_ax]
            if line_grid is not None:
                legend_axes += _plot_best_model_line_panel(
                    fig, line_grid, station_ids, station_to_scores,
                    mod_labels, colors, score_id, line_panel, plot_params)
            _scale_map_fonts(fig, plot_params)
            _fit_legends(fig, legend_axes)
            fig.savefig(img_dir / f"map_best_model_{score_id}.png",
                        bbox_inches="tight", facecolor="white", transparent=False)
        finally:
            plt.close(fig)


def save_scores_to_txt(station_scores: dict, labels, img_dir: Path):
    """
    Dump scores to txt file
    :param station_scores: {station_id: {model_label: {score_label: score_value}}}
    :param labels:
    :param img_dir:
    """
    import warnings

    if len(station_scores) == 0:
        warnings.warn("No scores to save to txt: do nothing")
        return

    txt_dir = img_dir / "txt_scores"
    txt_dir.mkdir(exist_ok=True)


    print(station_scores)
    print(labels)

    station_ids = sorted(station_scores)
    
    print(station_ids)

    score_ids = sorted(station_scores[station_ids[0]][labels[0]])

    index = pd.MultiIndex.from_product([station_ids, score_ids], names=["station", "score"])

    data = {lbl: [] for lbl in labels}
    for lbl in labels:
        for st_id in station_ids:
            for score_id in score_ids:
                data[lbl].append(station_scores[st_id][lbl][score_id])

    df = pd.DataFrame(index=index, data=data)

    txt_file = txt_dir / "scores.csv"

    with txt_file.open(mode="w") as f:
        f.write(df.to_string())
