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


def _fit_map_titles(fig, axes):
    renderer = RendererAgg(int(fig.bbox.width), int(fig.bbox.height), fig.dpi)
    for ax in axes:
        title_box = ax.title.get_window_extent(renderer)
        cell = ax.get_subplotspec().get_position(fig)
        left, right = fig.transFigure.transform([(cell.x0, 0), (cell.x1, 0)])[:, 0]
        center = (title_box.x0 + title_box.x1) / 2
        available_width = 1.8 * min(center - left, right - center)
        if title_box.width > available_width > 0:
            ax.title.set_fontsize(ax.title.get_fontsize() * available_width / title_box.width)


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

    dpi = plot_params.get("score_map_dpi", 96)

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

            extend = "max"
            if j < len(mod_labels):
                clevs = score_clevs[score_id]
                cmap = mpl.colormaps.get_cmap("Oranges").resampled(len(clevs) - 1)
            else:
                extend = "both"
                clevs = score_clevs[f"{score_id}_diff"]
                cmap = mpl.colormaps.get_cmap("seismic").resampled(len(clevs) - 1)

            norm = BoundaryNorm(clevs, cmap.N)

            assert len(coords_x) == len(vals)

            img = ax.scatter(coords_x, coords_y, c=vals,
                             cmap=cmap,
                             norm=norm,
                             edgecolors="k",
                             linewidths=0.3,
                             s=plot_params.get("score_map_marker_size", None),
                             zorder=10)

            # create an axes on the right side of ax. The width of cax will be 5%
            # of ax and the padding between cax and ax will be fixed at 0.05 inch.
            divider = make_axes_locatable(ax)
            cb_position = plot_params.get("score_map_colorbar_position", "right")
            cax = divider.append_axes(cb_position,
                                      size=plot_params.get("score_map_colorbar_fraction", "5%"),
                                      pad=0.05,
                                      axes_class=plt.Axes)

            orientation = "horizontal" if cb_position in ["top", "bottom"] else "vertical"

            cb = plt.colorbar(img, cax=cax, extend=extend, orientation=orientation)
            cb.ax.set_visible(j > 0 or only_one_model_label)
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

            ax.coastlines(resolution="10m", linewidth=0.05)
            lakes = cartopy.feature.NaturalEarthFeature(
                "physical", "lakes", "10m",
                edgecolor="k",
                facecolor="none"
            )
            ax.add_feature(lakes, linewidth=0.05)

            # set pannel titles
            if j < len(mod_labels):
                if i == 0:
                    ax.set_title(_map_title_label(mod_label) + "\n" +
                                 fr"$\overline{{{SCORE_LABELS[score_id]}}} = {val_mean:.3e}$")
                else:
                    ax.set_title(fr"$\overline{{{SCORE_LABELS[score_id]}}} = {val_mean:.3e}$")
            else:
                if i == 0:
                    ax.set_title(fr"$\Delta$[{_map_title_label(mod_labels[1])} -" +
                                 f"\n{_map_title_label(mod_labels[0])}]")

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

    _fit_map_titles(fig, map_axes)
    img = img_dir / f"map_scores{map_label}_{'-'.join(score_ids)}.pdf"
    
    # fig.tight_layout()
    fig.savefig(img, bbox_inches="tight", transparent=True)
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
    fig = plt.figure(figsize=figsize, dpi=plot_params.get("score_map_dpi", 96))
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
                clevs = ref_clevs[score_id]
                cmap = mpl.colormaps.get_cmap("Oranges").resampled(len(clevs) - 1)
                extend = "max"
            else:
                clevs = score_clevs[f"{score_id}_diff"]
                cmap = mpl.colormaps.get_cmap("seismic").resampled(len(clevs) - 1)
                extend = "both"

            ax = fig.add_subplot(gs[2 * i, j], projection=projection)
            map_axes.append(ax)
            finite = np.isfinite(vals)
            img = ax.scatter(np.asarray(coords_x)[finite], np.asarray(coords_y)[finite],
                             c=vals[finite],
                             cmap=cmap,
                             norm=BoundaryNorm(clevs, cmap.N),
                             edgecolors="k",
                             linewidths=0.3,
                             s=plot_params.get("score_map_marker_size", None),
                             zorder=10)

            cb_position = plot_params.get("score_map_colorbar_position", "right")
            cax = make_axes_locatable(ax).append_axes(
                cb_position, size=plot_params.get("score_map_colorbar_fraction", "5%"),
                pad=0.05, axes_class=plt.Axes)
            orientation = "horizontal" if cb_position in ["top", "bottom"] else "vertical"
            cb = plt.colorbar(img, cax=cax, extend=extend, orientation=orientation)
            cb.set_label(f"({SCORE_UNITS[score_id]})")
            cax.tick_params(axis="x", rotation=45)

            ax.coastlines(resolution="10m", linewidth=0.05)
            ax.add_feature(cartopy.feature.NaturalEarthFeature(
                "physical", "lakes", "10m", edgecolor="k", facecolor="none"), linewidth=0.05)

            title = fr"$\overline{{{SCORE_LABELS[score_id]}}} = {val_mean:.3e}$"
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
                         color=model_colors[lbl], linewidth=1)
        line_ax.axhline(0, color="black", linewidth=0.7)
        line_ax.set_xlabel("Station index (0-based)")
        line_ax.set_ylabel(fr"$\Delta {SCORE_LABELS[score_id]}$ ({SCORE_UNITS[score_id]})")
        line_ax.grid(True, alpha=0.3)
        if other_labels:
            handles, labels = line_ax.get_legend_handles_labels()
            legend_ax.legend(handles, labels, loc="center left")

    _fit_map_titles(fig, map_axes)

    out_file = img_dir / f"map_scores_vs_ref{map_label}_{'-'.join(score_ids)}.pdf"
    fig.savefig(out_file, bbox_inches="tight", facecolor="white", transparent=False)
    plt.close(fig)
    pd.DataFrame({"station_index": np.arange(len(line_stids)), "station_id": line_stids}).to_csv(
        out_file.with_suffix(".stations.csv"), index=False)


def plot_best_model_maps(station_to_scores, mod_labels, data_paths, img_dir: Path,
                         plot_params=None, score_ids=None):
    """Plot each station's lowest finite error and the fraction won by each model.

    Stations where the best and second-best scores are within 2% of the best score
    are grouped as "No clear best". Stations without coordinates or any finite
    score for the metric are excluded from both the map and its percentages.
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
        fig = plt.figure(figsize=(13, 6), dpi=plot_params.get("score_map_dpi", 96))
        try:
            gs = fig.add_gridspec(1, 2, width_ratios=(1, 2.5), wspace=0.15)
            pie_ax = fig.add_subplot(gs[0, 0])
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
            pie_ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.05))
            pie_ax.set_title(f"Best model at {len(winners)} stations")

            map_ax = fig.add_subplot(gs[0, 1], projection=projection)
            map_ax.set_global()
            map_ax.coastlines(resolution="10m", linewidth=0.05)
            map_ax.add_feature(cartopy.feature.NaturalEarthFeature(
                "physical", "lakes", "10m", edgecolor="k", facecolor="none"), linewidth=0.05)
            points = station_info.loc[station_ids]
            map_ax.scatter(points[io_manager.LON_COL_NAME], points[io_manager.LAT_COL_NAME],
                           c=[colors[i] for i in winners], transform=ccrs.PlateCarree(),
                           edgecolors="k", linewidths=0.3,
                           s=plot_params.get("score_map_marker_size", None), zorder=10)
            map_ax.set_title(fr"Lowest ${SCORE_LABELS[score_id]}$")
            fig.savefig(img_dir / f"map_best_model_{score_id}.pdf",
                        bbox_inches="tight", transparent=True)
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
