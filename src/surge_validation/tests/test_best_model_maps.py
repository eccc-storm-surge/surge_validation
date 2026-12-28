import matplotlib
matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest
from cartopy.mpl.geoaxes import GeoAxes
from matplotlib.axes import Axes
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure
from matplotlib.transforms import Bbox

from surge_validation.maps import b2b_scores_scatter as maps


def test_best_model_maps_use_available_scores_and_show_ties(tmp_path, monkeypatch):
    coords = {
        "A": pd.DataFrame({"lat": [1., 2., 3., 4.], "lon": [11., 12., 13., 14.]},
                          index=["a", "b", "tie", "no_score"]),
        "B": pd.DataFrame({"lat": [5., np.nan], "lon": [15., 16.]},
                          index=["only_b", "no_coord"]),
    }
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords[path])
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    pies, scatters = [], []
    original_pie, original_scatter = Axes.pie, GeoAxes.scatter

    def capture_pie(ax, values, *args, **kwargs):
        pies.append((list(values), kwargs["colors"]))
        return original_pie(ax, values, *args, **kwargs)

    def capture_scatter(ax, x, y, *args, **kwargs):
        scatters.append((list(x), list(y), kwargs["c"]))
        return original_scatter(ax, x, y, *args, **kwargs)

    monkeypatch.setattr(Axes, "pie", capture_pie)
    monkeypatch.setattr(GeoAxes, "scatter", capture_scatter)

    def score(value):
        return {"gamma2": value, "sigma": value, "rmse": value}

    scores = {
        "a": {"A": score(1.), "B": score(2.)},
        "b": {"A": score(2.), "B": score(1.)},
        "tie": {"A": score(1.), "B": score(1.)},
        "only_b": {"A": score(np.nan), "B": score(3.)},
        "no_score": {"A": score(np.nan), "B": score(np.inf)},
        "no_coord": {"A": score(1.)},
    }
    maps.plot_best_model_maps(scores, ["A", "B"], {"A": "A", "B": "B"}, tmp_path)

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "map_best_model_gamma2.png", "map_best_model_rmse.png", "map_best_model_sigma.png"
    ]
    assert len(pies) == len(scatters) == 3
    for (counts, pie_colors), (x, y, map_colors) in zip(pies, scatters):
        assert counts == [1, 2, 1]
        assert set(zip(x, y)) == {(11., 1.), (12., 2.), (13., 3.), (15., 5.)}
        colors_at_lon = dict(zip(x, map_colors))
        assert to_rgba(colors_at_lon[11.]) == to_rgba(pie_colors[0])
        assert to_rgba(colors_at_lon[12.]) == to_rgba(pie_colors[1])
        assert to_rgba(colors_at_lon[15.]) == to_rgba(pie_colors[1])
        assert to_rgba(colors_at_lon[13.]) == to_rgba(pie_colors[2])


def test_best_model_maps_warn_when_no_valid_scores(tmp_path, monkeypatch):
    coords = pd.DataFrame({"lat": [0.], "lon": [1.]}, index=["station"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords)
    with pytest.warns(UserWarning, match="No stations"):
        maps.plot_best_model_maps({"station": {"A": {"gamma2": np.nan}}},
                                  ["A"], {"A": "unused"}, tmp_path)
    assert not list(tmp_path.iterdir())


def test_best_model_map_draws_south_to_north(tmp_path, monkeypatch):
    coords = pd.DataFrame({"lat": [40., -30., 10.], "lon": [10., 20., 30.]},
                          index=["north", "south", "middle"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_scatter = GeoAxes.scatter
    calls = []

    def capture(ax, x, y, *args, **kwargs):
        calls.append((list(x), list(y), kwargs["c"], kwargs["s"]))
        return original_scatter(ax, x, y, *args, **kwargs)

    monkeypatch.setattr(GeoAxes, "scatter", capture)
    scores = {
        station: {"A": {"gamma2": a, "sigma": a, "rmse": a},
                  "B": {"gamma2": b, "sigma": b, "rmse": b}}
        for station, a, b in [("north", 1., 2.), ("south", 2., 1.), ("middle", 1., 1.)]
    }
    maps.plot_best_model_maps(
        scores, ["A", "B"], {"A": "a", "B": "b"}, tmp_path,
        plot_params={"score_map_marker_size": 5})

    colors = maps.default_params.get_color_list()
    assert len(calls) == 3
    for x, y, point_colors, size in calls:
        assert x == [20., 30., 10.]
        assert y == [-30., 10., 40.]
        assert [to_rgba(c) for c in point_colors] == [
            to_rgba(colors[1]), to_rgba("#808080"), to_rgba(colors[0])]
        assert size == 5


def test_pie_legend_keeps_small_percentages_readable(tmp_path, monkeypatch):
    labels = ["A", "B", "C", "D", "E"]
    winners = ["A"] * 544 + ["B"] * 2 + ["C"] * 2 + ["D"] + ["tie"]
    station_ids = [str(i) for i in range(len(winners))]
    coords = pd.DataFrame({"lat": np.linspace(-60, 60, len(winners)),
                           "lon": np.zeros(len(winners))}, index=station_ids)
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_savefig = Figure.savefig
    checked = []

    def check_legend(fig, *args, **kwargs):
        fig.canvas.draw()
        pie_ax = fig.axes[0]
        texts = pie_ax.get_legend().get_texts()
        assert [text.get_text() for text in texts] == [
            "A (544, 98.9%)", "B (2, 0.4%)", "C (2, 0.4%)",
            "D (1, 0.2%)", "E (0, 0.0%)", "No clear best (1, 0.2%)",
        ]
        assert not any("%" in text.get_text() for text in pie_ax.texts)
        boxes = [text.get_window_extent(fig.canvas.get_renderer()) for text in texts]
        assert all(not a.overlaps(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        checked.append(True)
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", check_legend)
    scores = {
        stid: {label: {"rmse": 0. if label == winner or
                       (winner == "tie" and label in ("A", "B")) else 1.}
               for label in labels}
        for stid, winner in zip(station_ids, winners)
    }
    maps.plot_best_model_maps(scores, labels, {label: label for label in labels},
                              tmp_path, score_ids=["rmse"])
    assert checked == [True]


def _line_axes(fig):
    return [ax for ax in fig.axes if ax.get_xlabel().startswith("Station index")]


def test_best_model_line_panel_is_opt_in_and_follows_map_order(tmp_path, monkeypatch):
    coords = pd.DataFrame({"lat": [40., -30., 10.], "lon": [10., 20., 30.]},
                          index=["north", "south", "middle"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    captured = []
    original_savefig = Figure.savefig

    def save(fig, *args, **kwargs):
        captured.append(fig)
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", save)
    scores = {station: {"A": {"rmse": a}, "B": {"rmse": b}}
              for station, a, b in [("north", 0.1, 0.4), ("south", 0.3, 0.2),
                                    ("middle", 0.2, 0.2)]}
    data_paths = {"A": "a", "B": "b"}

    maps.plot_best_model_maps(scores, ["A", "B"], data_paths, tmp_path)
    assert _line_axes(captured[0]) == []

    maps.plot_best_model_maps(scores, ["A", "B"], data_paths, tmp_path,
                              plot_params={"best_model_line_panel": {}})
    line_axes = _line_axes(captured[1])
    assert len(line_axes) == 1
    line_ax = line_axes[0]
    # score labels carry LaTeX, so they must be inside math mode or they are
    # printed literally: sigma arrives as \sigma_{{\varepsilon}}, not a symbol
    assert line_ax.get_ylabel() == r"$RMSE$ (m)"
    # the model legend lives in its own row above the panel
    legend_axes = [ax for ax in captured[1].axes if ax.get_title() == r"$RMSE$ by station"]
    assert len(legend_axes) == 1
    assert [text.get_text() for text in legend_axes[0].get_legend().texts] == ["A", "B"]
    # the curves are thin so that stacked stations stay visible, which would
    # leave the legend swatches just as thin and the hues indistinguishable
    assert [line.get_linewidth() for line in legend_axes[0].get_legend().legend_handles] == [
        maps.SCORE_LEGEND_LINEWIDTH] * 2
    assert [line.get_label() for line in line_ax.lines] == ["A", "B"]
    colors = maps.default_params.get_color_list()
    assert [to_rgba(line.get_color()) for line in line_ax.lines] == [
        to_rgba(colors[0]), to_rgba(colors[1])]
    # same south-to-north station order as the map
    for line, expected in zip(line_ax.lines, ([0.3, 0.2, 0.1], [0.2, 0.2, 0.4])):
        assert list(line.get_xdata()) == [0, 1, 2]
        np.testing.assert_allclose(line.get_ydata(), expected)
    # log scale by default, translucent so overlapping models stay visible
    assert line_ax.get_yscale() == "log"
    assert [line.get_alpha() for line in line_ax.lines] == [0.7, 0.7]

    maps.plot_best_model_maps(scores, ["A", "B"], data_paths, tmp_path,
                              plot_params={"best_model_line_panel": {"linewidth": 2,
                                                                     "log_scale": False},
                                           "score_line_limits": {"rmse": (0.0, 0.5)}})
    line_ax = _line_axes(captured[2])[0]
    assert line_ax.get_yscale() == "linear"
    assert line_ax.get_ylim() == (0.0, 0.5)
    assert [line.get_linewidth() for line in line_ax.lines] == [2, 2]


def test_best_model_legends_stay_inside_their_columns(tmp_path, monkeypatch):
    """Long model names must not spill over the pie, the map or the panel."""
    labels = ["ECCC_GDSPS (TWL)", "UND-ANL_GADCIRC-btp (TWL)",
              "GOOGLE-50KM (TWL)", "GTSM (TWL)"]
    station_ids = [f"station-{index}" for index in range(6)]
    coords = pd.DataFrame({"lat": np.linspace(-60, 60, len(station_ids)),
                           "lon": np.zeros(len(station_ids))}, index=station_ids)
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    scores = {stid: {label: {"rmse": 0.1 + 0.01 * index}
                     for index, label in enumerate(labels)} for stid in station_ids}
    checked = []
    original_savefig = Figure.savefig

    def save(fig, *args, **kwargs):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        legend_boxes = []
        for ax in fig.axes:
            legend = ax.get_legend()
            if legend is None:
                continue
            cell = ax.get_subplotspec().get_position(fig)
            cell_box = Bbox.from_extents(cell.x0 * fig.bbox.width, cell.y0 * fig.bbox.height,
                                         cell.x1 * fig.bbox.width, cell.y1 * fig.bbox.height)
            box = legend.get_window_extent(renderer)
            assert box.x0 >= cell_box.x0 - 1 and box.x1 <= cell_box.x1 + 1, (
                f"legend escapes its column horizontally: {box} outside {cell_box}")
            assert box.y0 >= cell_box.y0 - 1 and box.y1 <= cell_box.y1 + 1, (
                f"legend escapes its column vertically: {box} outside {cell_box}")
            legend_boxes.append(box)
        assert len(legend_boxes) == 2  # the pie legend and the panel legend
        assert not legend_boxes[0].overlaps(legend_boxes[1])
        checked.append(True)
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", save)
    maps.plot_best_model_maps(scores, labels, {label: "path" for label in labels}, tmp_path,
                              plot_params={"best_model_line_panel": {}}, score_ids=["rmse"])
    assert checked == [True]


def test_line_panel_uses_log_scale_only_when_all_values_are_positive(tmp_path, monkeypatch):
    """gamma2 and ME(P-O) go negative; RMSE and sigma never do."""
    coords = pd.DataFrame({"lat": [10., 20.], "lon": [10., 20.]}, index=["s1", "s2"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    captured = []
    original_savefig = Figure.savefig

    def save(fig, *args, **kwargs):
        captured.append(fig)
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", save)
    data_paths = {"A": "a", "B": "b"}

    def plot(values, panel=None, plot_params=None):
        scores = {"s1": {"A": {"rmse": values[0]}, "B": {"rmse": values[1]}},
                  "s2": {"A": {"rmse": values[2]}, "B": {"rmse": values[3]}}}
        params = {"best_model_line_panel": panel or {}}
        params.update(plot_params or {})
        maps.plot_best_model_maps(scores, ["A", "B"], data_paths, tmp_path,
                                  plot_params=params, score_ids=["rmse"])
        return _line_axes(captured[-1])[0]

    # all strictly positive -> log
    assert plot([0.05, 0.1, 0.2, 0.4]).get_yscale() == "log"
    # a zero or a negative anywhere -> linear, and the ylim applies again
    for values in ([0.0, 0.1, 0.2, 0.4], [0.05, -0.1, 0.2, 0.4]):
        line_ax = plot(values)
        assert line_ax.get_yscale() == "linear"
        assert line_ax.get_ylim() == (0.0, 1.0)
    # NaNs are ignored when deciding, but a real zero still rules log out
    scores = {"s1": {"A": {"rmse": 0.1}, "B": {"rmse": np.nan}},
              "s2": {"A": {"rmse": np.nan}, "B": {"rmse": 0.2}}}
    maps.plot_best_model_maps(scores, ["A", "B"], data_paths, tmp_path,
                              plot_params={"best_model_line_panel": {}}, score_ids=["rmse"])
    assert _line_axes(captured[-1])[0].get_yscale() == "log"
    # an explicit setting always wins
    assert plot([0.05, 0.1, 0.2, 0.4], {"log_scale": False}).get_yscale() == "linear"
    assert plot([0.05, -0.1, 0.2, 0.4], {"log_scale": True}).get_yscale() == "log"
