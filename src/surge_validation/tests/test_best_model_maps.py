import matplotlib
matplotlib.use("Agg")

import numpy as np
import pandas as pd
import pytest
from cartopy.mpl.geoaxes import GeoAxes
from matplotlib.axes import Axes
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure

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
        "map_best_model_gamma2.pdf", "map_best_model_rmse.pdf", "map_best_model_sigma.pdf"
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
