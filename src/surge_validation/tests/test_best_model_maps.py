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
