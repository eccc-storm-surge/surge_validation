import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import MaxNLocator
from surge_validation.utils.station_plots import should_plot_station

# colorbar limit (m) for annual extreme error maps; larger values use the extend arrows
MAX_COLORBAR_ERROR = 3.0

# colorbar limit (m) for annual extreme error difference maps (vs reference)
MAX_COLORBAR_ERROR_DIFF = 0.5

# y-axis limit (m) for the annual extreme error box plots; station/model points
# exceeding this are written to cumsum_error_too_big.csv next to the plot file
MAX_BOX_PLOT_CUMSUM_ERROR = 2.0


def calculate_annual_extreme_errors(model_label_to_series: dict[str, pd.Series],
                                    options: dict) -> dict[str, dict[int, dict[str, float]]]:
    """Sum absolute model-observation differences for matched annual events."""
    n_extremes = options["n_extremes_per_year"]
    duration = options["max_event_duration"]
    extreme_types = options["extreme_types"]
    if n_extremes <= 0:
        raise ValueError("n_extremes_per_year must be positive")
    if duration < pd.Timedelta(0):
        raise ValueError("max_event_duration must be nonnegative")
    if any(et not in ("min", "max") for et in extreme_types):
        raise ValueError(f"Unknown extreme types: {extreme_types}")

    observations = model_label_to_series["obs"]
    events = {}
    for year, data in observations.groupby(observations.index.year):
        events[year] = {}
        for et in extreme_types:
            remaining = data[np.isfinite(data)]
            events[year][et] = []
            for _ in range(n_extremes):
                if remaining.empty:
                    break
                time = remaining.idxmin() if et == "min" else remaining.idxmax()
                events[year][et].append((time, remaining.loc[time]))
                remaining = remaining[
                    (remaining.index < time - duration) | (remaining.index > time + duration)
                ]

    errors = {}
    for label, series in model_label_to_series.items():
        if label == "obs":
            continue
        errors[label] = {}
        for year, year_events in events.items():
            data = series[series.index.year == year]
            errors[label][year] = {}
            for et, obs_events in year_events.items():
                event_errors = []
                for time, obs_value in obs_events:
                    window = data[(data.index >= time - duration) & (data.index <= time + duration)]
                    window = window[np.isfinite(window)]
                    if not window.empty:
                        model_value = window.min() if et == "min" else window.max()
                        event_errors.append(abs(model_value - obs_value))
                errors[label][year][et] = float(sum(event_errors)) if event_errors else np.nan
    return errors


def plot_annual_extremes(model_label_to_series: dict[str, pd.Series],
                         station_id: str,
                         station_name: str,
                         label_to_color: dict,
                         options: dict,
                         img_dir: Path,
                         overwrite: bool = False):
    """Plot annual sums of absolute errors for observed extreme events."""
    label_to_color.setdefault("obs", "k")
    errors = calculate_annual_extreme_errors(model_label_to_series, options)
    years = sorted(set().union(*(year_scores.keys() for year_scores in errors.values())))
    img_dir.mkdir(parents=True, exist_ok=True)

    for et in options["extreme_types"]:
        img_file = img_dir / f"{station_id}_{et}.png"
        if not should_plot_station(img_file, {"overwrite_station_plots": overwrite}):
            continue
        fig, ax = plt.subplots()
        try:
            for label, year_scores in errors.items():
                values = [year_scores.get(year, {}).get(et, np.nan) for year in years]
                ax.plot(years, values, label=label, color=label_to_color[label], marker="o")
            ax.set_title(f"{station_name} ({station_id})\nAnnual {et}: sum of absolute event errors")
            ax.set_xlabel("Year")
            ax.set_ylabel("Sum of |model - observation| (m)")
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
            if errors:
                ax.legend(bbox_to_anchor=(0, -0.2), loc="upper left", borderaxespad=0)
            ax.grid(True)
            fig.savefig(img_file, bbox_inches="tight")
        finally:
            plt.close(fig)
    return errors


def plot_all_stations_annual_extrema_scatter(stid_label_to_year_to_extreme,
                                             label_to_color: dict,
                                             options: dict,
                                             img_dir: Path):
    """Plot annual extreme-event errors against year for all stations."""
    if "b2b_annual_extremes" not in options:
        return

    extreme_types = options["b2b_annual_extremes"]["extreme_types"]
    years = sorted({year for scores in stid_label_to_year_to_extreme.values()
                    for year_scores in scores.values() for year in year_scores})
    if not years:
        warnings.warn("No annual extreme errors to plot for any station")
        return
    img_dir.mkdir(parents=True, exist_ok=True)

    for et in extreme_types:
        fig, ax = plt.subplots()
        try:
            model_points = []
            for label, color in label_to_color.items():
                points = [(year, values[et])
                          for station_scores in stid_label_to_year_to_extreme.values()
                          for year, values in station_scores.get(label, {}).items()
                          if et in values and np.isfinite(values[et])]
                if points:
                    model_points.append((label, color, points))
            if not model_points:
                warnings.warn(f"No annual {et} extreme errors to plot for any station")
                continue
            # One box per model and year, side by side within each year
            n_models = len(model_points)
            width = 0.7 / n_models
            offsets = (np.arange(n_models) - (n_models - 1) / 2) * width
            for (label, color, points), dx in zip(model_points, offsets):
                year_to_values = {}
                for year, value in points:
                    year_to_values.setdefault(year, []).append(value)
                plot_years = sorted(year_to_values)
                y = [value for _, value in points]
                plot_label = f"{label} (mean={np.mean(y):.3f} m, n={len(y)})"
                bp = ax.boxplot([year_to_values[year] for year in plot_years],
                                positions=[year + dx for year in plot_years],
                                widths=width * 0.9, patch_artist=True, manage_ticks=False,
                                showmeans=True, flierprops={"markersize": 3},
                                meanprops={"marker": "D", "markerfacecolor": "white",
                                           "markeredgecolor": "black", "markersize": 4})
                for box in bp["boxes"]:
                    box.set(facecolor=color, alpha=0.8)
                for median in bp["medians"]:
                    median.set(color="black")
                ax.fill_between([], [], [], color=color, label=plot_label)
            ax.set_title(f"Annual {et}: sum of absolute event errors\nAll stations ({years[0]}-{years[-1]})")
            ax.set_xlabel("Year")
            ax.set_ylabel("Sum of |model - observation| (m)")
            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
            ax.set_ylim(0, MAX_BOX_PLOT_CUMSUM_ERROR)
            ax.legend(bbox_to_anchor=(0, -0.2), loc="upper left", borderaxespad=0)
            ax.grid(True, axis="y")
            # Shade alternate years to separate the groups
            for year in years[::2]:
                ax.axvspan(year - 0.5, year + 0.5, color="0.9", zorder=0)
            ax.set_xlim(years[0] - 0.5, years[-1] + 0.5)
            img_file = img_dir / f"scatter_all_stations_{et}_y{years[0]}-{years[-1]}.png"
            fig.savefig(img_file, bbox_inches="tight")
            # record station/model points whose cumsum error exceeds the y-axis limit
            too_big = [(stid, label, year, values[et])
                       for stid, station_scores in stid_label_to_year_to_extreme.items()
                       for label, year_scores in station_scores.items()
                       for year, values in year_scores.items()
                       if et in values and np.isfinite(values[et])
                       and values[et] > MAX_BOX_PLOT_CUMSUM_ERROR]
            if too_big:
                csv_file = img_file.with_name("cumsum_error_too_big.csv")
                pd.DataFrame(too_big, columns=["station_id", "model", "year", "cumsum_error"]) \
                    .to_csv(csv_file, index=False)
        finally:
            plt.close(fig)


def mean_annual_extreme_errors(station_errors, model_labels, extreme_types):
    """Average finite annual event-error sums at each station and model."""
    scores = {}
    for stid, model_errors in station_errors.items():
        scores[stid] = {}
        for label in model_labels:
            year_errors = model_errors.get(label, {})
            model_scores = {"count": 1}
            for et in extreme_types:
                values = [values.get(et, np.nan) for values in year_errors.values()]
                values = np.asarray(values, dtype=float)
                values = values[np.isfinite(values)]
                model_scores[f"annual_{et}"] = float(values.mean()) if values.size else np.nan
            scores[stid][label] = model_scores
    return scores


def plot_annual_extreme_maps(station_errors, model_labels, data_paths, img_dir, options):
    """Plot annual mean errors relative to the reference and best-model maps."""
    from surge_validation.maps import b2b_scores_scatter

    extreme_types = options["b2b_annual_extremes"]["extreme_types"]
    score_ids = [f"annual_{et}" for et in extreme_types]
    scores = mean_annual_extreme_errors(station_errors, model_labels, extreme_types)
    ref_label = options.get("b2b_ref_label")
    if ref_label is None:
        warnings.warn("No b2b_ref_label configured; skipping annual extreme reference maps")
    elif ref_label not in model_labels:
        raise ValueError(f"Reference label {ref_label!r} is not among the model labels")
    else:
        for score_id in score_ids:
            reference = [station[ref_label][score_id] for station in scores.values()
                         if np.isfinite(station[ref_label][score_id])]
            if not reference:
                warnings.warn(f"No finite reference {score_id} scores; skipping reference map")
                continue
            differences = [station[label][score_id] - station[ref_label][score_id]
                           for station in scores.values() for label in model_labels
                           if label != ref_label
                           and np.isfinite(station[label][score_id])
                           and np.isfinite(station[ref_label][score_id])]
            if len(model_labels) > 1 and not differences:
                warnings.warn(f"No finite {score_id} differences from the reference")
            ref_max = min(max(reference) or 1.0, MAX_COLORBAR_ERROR)
            diff_max = min(max((abs(value) for value in differences), default=0.0) or 1.0,
                           MAX_COLORBAR_ERROR_DIFF)
            levels = {score_id: np.linspace(0, ref_max, 6),
                      f"{score_id}_diff": np.linspace(-diff_max, diff_max, 8)}
            b2b_scores_scatter.plot_score_maps_vs_ref(
                scores, model_labels, data_paths, img_dir, ref_label=ref_label,
                score_ids=[score_id], plot_params=options, score_clevs=levels,
                allow_missing_scores=True)

    b2b_scores_scatter.plot_best_model_maps(
        scores, model_labels, data_paths, img_dir, plot_params=options, score_ids=score_ids)
