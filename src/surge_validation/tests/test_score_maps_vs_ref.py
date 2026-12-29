import matplotlib
matplotlib.use("Agg")

from io import BytesIO
from datetime import datetime
from importlib import import_module

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from cartopy.mpl.geoaxes import GeoAxes
from matplotlib.figure import Figure
from matplotlib.axes import Axes

from surge_validation.maps import b2b_scores_scatter as maps


@pytest.mark.parametrize("figsize", [(25, 10), (12, 8)])
@pytest.mark.parametrize("colorbar_position", ["bottom", "right"])
def test_reference_map_titles_fit_columns(tmp_path, monkeypatch, figsize, colorbar_position):
    labels = [
        "ECCC_GDSPS (Surge)",
        "UND-ANL_GADCIRC-btp (Surge)",
        "GOOGLE-50KM (Surge)",
        "GTSM (Surge)",
        "IHCantabria_ERA5 (Surge)",
        "An-extraordinarily-long-model-name (Surge)",
    ]
    coords = pd.DataFrame({"lat": [45.], "lon": [-60.]}, index=["station"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)

    original_savefig = Figure.savefig
    title_groups = []

    def check_titles(fig, *args, **kwargs):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        axes = [ax for ax in fig.axes if isinstance(ax, GeoAxes)]
        line_axes = [ax for ax in fig.axes if ax.get_xlabel().startswith("Station index")]
        assert len(line_axes) == 2
        line_boxes = [ax.get_tightbbox(renderer) for ax in line_axes]
        assert not line_boxes[0].overlaps(line_boxes[1])
        assert all(not line_box.overlaps(ax.get_tightbbox(renderer))
                   for line_box in line_boxes for ax in axes)
        for row in (axes[:len(labels)], axes[len(labels):]):
            boxes = [ax.title.get_window_extent(renderer) for ax in row]
            assert all(not left.overlaps(right) for left, right in zip(boxes, boxes[1:]))
        title_groups.extend(ax.get_title() for ax in axes)
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", check_titles)
    scores = {"station": {label: {"rmse": 0.1 * (i + 1), "sigma": 0.1, "count": 1}
                          for i, label in enumerate(labels)}}
    maps.plot_score_maps_vs_ref(
        scores, labels, {label: label for label in labels}, tmp_path,
        ref_label=labels[0], score_ids=["rmse", "sigma"],
        plot_params={"score_map_figsize": figsize, "score_map_colorbar_position": colorbar_position},
    )

    assert title_groups[0].startswith("ref=ECCC_GDSPS\n(Surge)\n")
    # only the difference panels plot label - ref, so only they carry a delta
    assert "\\Delta" not in title_groups[0]
    for label, title in zip(labels[1:], title_groups[1:len(labels)]):
        assert title.startswith(label.removesuffix(" (Surge)") + "-ref\n(Surge)\n")
        assert "\\overline{\\Delta" in title
    assert (tmp_path / "map_scores_vs_ref_rmse-sigma.png").is_file()


def test_score_map_titles_fit_columns(tmp_path, monkeypatch):
    labels = ["ECCC_GDSPS (SURGE_FLT_LOWFREQ)",
              "UND-ANL_GADCIRC-btp (SURGE_FLT_LOWFREQ)",
              "GOOGLE-50KM (SURGE_FLT_LOWFREQ)",
              "GTSM (SURGE_FLT_LOWFREQ)",
              "IHCantabria_ERA5 (SURGE_FLT_LOWFREQ)"]
    coords = pd.DataFrame({"lat": [45.], "lon": [-60.]}, index=["station"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_savefig = Figure.savefig

    def check_titles(fig, *args, **kwargs):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        axes = [ax for ax in fig.axes if isinstance(ax, GeoAxes)]
        boxes = [ax.title.get_window_extent(renderer) for ax in axes[:len(labels) + 1]]
        assert all(not left.overlaps(right) for left, right in zip(boxes, boxes[1:]))
        for index, (label, ax) in enumerate(zip(labels, axes)):
            # the first panel is the baseline the delta panel refers to
            prefix = "ref=" if index == 0 else ""
            assert ax.get_title().startswith(
                prefix + label.replace(" (", "\n(", 1) + "\n")
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", check_titles)
    scores = {"station": {label: {"rmse": 0.1, "count": 1} for label in labels}}
    maps.plot_score_maps(scores, labels, {label: label for label in labels}, tmp_path,
                         score_ids=["rmse"], plot_params={"score_map_figsize": (12, 8)})


@pytest.mark.parametrize("experiment, spectra, tide_constituents", [
    ("twl", True, True),
    ("surge", True, False),
    ("surge_daily_max", False, False),  # daily maxima: no spectra
    ("surge_flt_lowfreq", True, False),
    ("tide", True, True),
    ("twl_no_google", True, True),
    ("tide_no_google", True, True),
])
def test_surgemip_experiments_enable_reference_and_best_model_maps(
        monkeypatch, experiment, spectra, tide_constituents):
    module = import_module(f"surge_validation.experiments.surgemip.{experiment}")
    captured = {}
    monkeypatch.setattr(module.io_manager, "get_station_id_intersect", lambda paths: [])
    monkeypatch.setattr(module, "compare_forecast", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(module.default_params, "vname_to_limits", {})
    module.fc(station_dict={}, st_date=datetime(2013, 1, 1), en_date=datetime(2018, 12, 31))
    options = captured["options"]
    assert options["b2b_ref_label"] in captured["exp_id_to_path"]
    assert options["b2b_ref_label"].startswith("ECCC_GDSPS")
    assert options["b2b_station_order_file"] == "config/sorted_GESLA.csv"
    assert options["plot_best_model_maps"]
    # every surgemip experiment opts into the per-station panel
    assert options["best_model_line_panel"] == {}
    assert options["plot_spectra"] is spectra
    assert options["plot_tide_constituents"] is tide_constituents
    # seasonal plots are disabled everywhere in surgemip
    assert options["b2b_split_seasons"] == {}


@pytest.mark.parametrize("vs_ref", [False, True])
def test_score_map_station_order_and_values(tmp_path, monkeypatch, vs_ref):
    coords = pd.DataFrame({"lat": [40., -30., 10.], "lon": [10., 20., 30.]},
                          index=["north", "south", "middle"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_scatter = GeoAxes.scatter
    calls = []

    def capture(ax, x, y, *args, **kwargs):
        calls.append((list(x), list(y), list(kwargs["c"]), kwargs["s"]))
        return original_scatter(ax, x, y, *args, **kwargs)

    monkeypatch.setattr(GeoAxes, "scatter", capture)
    scores = {
        station: {"A": {"rmse": value, "count": 1},
                  "B": {"rmse": value + 0.02, "count": 1}}
        for station, value in [("north", 0.1), ("south", 0.2), ("middle", 0.3)]
    }
    fn = maps.plot_score_maps_vs_ref if vs_ref else maps.plot_score_maps
    fn(scores, ["A", "B"], {"A": "a", "B": "b"}, tmp_path,
       score_ids=["rmse"], plot_params={"score_map_marker_size": 5})

    order = [1, 2, 0]
    assert len(calls) == (2 if vs_ref else 3)
    for x, y, _, size in calls:
        assert x == [coords.iloc[i]["lon"] for i in order]
        assert y == [coords.iloc[i]["lat"] for i in order]
        assert size == 5
    assert calls[0][2] == pytest.approx(np.array([0.1, 0.2, 0.3])[order])
    assert calls[1][2] == pytest.approx(
        [0.02] * 3 if vs_ref else np.array([0.12, 0.22, 0.32])[order])
    if not vs_ref:
        assert calls[2][2] == pytest.approx([0.02] * 3)


@pytest.mark.parametrize("custom_order", [False, True])
def test_reference_lines_follow_station_order_and_show_gaps(tmp_path, monkeypatch, custom_order):
    coords = pd.DataFrame({"lat": [40., -30., 10.], "lon": [10., 20., 30.]},
                          index=["north", "south", "middle"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_savefig = Figure.savefig
    captured = []
    line_limits = []

    def save(fig, *args, **kwargs):
        axes = [ax for ax in fig.axes if type(ax) is Axes and ax.get_xlabel().startswith("Station index")]
        assert len(axes) == 1
        line_limits.append(axes[0].get_ylim())
        captured.extend((line.get_label(), list(line.get_xdata()), list(line.get_ydata()))
                        for line in axes[0].lines if not line.get_label().startswith("_"))
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", save)
    scores = {
        "north": {"A": {"rmse": 1., "count": 1}, "B": {"rmse": 4.}, "C": {"rmse": 3.}},
        "south": {"A": {"rmse": 2., "count": 1}, "B": {"rmse": 1.}},
        "middle": {"A": {"rmse": 1., "count": 1}, "B": {"rmse": np.nan}, "C": {"rmse": 1.}},
    }
    options = {}
    if custom_order:
        order_file = tmp_path / "order.csv"
        pd.DataFrame({"station_id": ["north", "unused", "south", "middle"]}).to_csv(order_file, index=False)
        options["b2b_station_order_file"] = order_file
    maps.plot_score_maps_vs_ref(scores, ["A", "B", "C"], {x: x for x in "ABC"},
                                tmp_path, ref_label="A", score_ids=["rmse"],
                                plot_params=options, allow_missing_scores=True)
    expected_ids = ["north", "south", "middle"] if custom_order else ["south", "middle", "north"]
    expected_b = [3., -1., np.nan] if custom_order else [-1., np.nan, 3.]
    expected_c = [2., np.nan, 0.] if custom_order else [np.nan, 0., 2.]
    assert [row[0] for row in captured] == ["B", "C"]
    for _, x, _ in captured:
        assert x == [0, 1, 2]
    np.testing.assert_allclose(captured[0][2], expected_b, equal_nan=True)
    np.testing.assert_allclose(captured[1][2], expected_c, equal_nan=True)
    stations = pd.read_csv(tmp_path / "map_scores_vs_ref_rmse.stations.csv")
    assert stations["station_index"].tolist() == [0, 1, 2]
    assert stations["station_id"].tolist() == expected_ids
    assert line_limits == [(0.0, 1.0)]


def test_reference_line_limits_are_configurable(tmp_path, monkeypatch):
    coords = pd.DataFrame({"lat": [0.], "lon": [1.]}, index=["station"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping",
                        lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_savefig = Figure.savefig
    limits = []

    def save(fig, *args, **kwargs):
        axes = [ax for ax in fig.axes if ax.get_xlabel().startswith("Station index")]
        limits.append(axes[0].get_ylim())
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", save)
    scores = {"station": {"A": {"rmse": 0.1, "count": 1}, "B": {"rmse": 0.2}}}
    maps.plot_score_maps_vs_ref(
        scores, ["A", "B"], {"A": "a", "B": "b"}, tmp_path,
        ref_label="A", score_ids=["rmse"],
        plot_params={"score_line_limits": {"rmse_diff": (-0.5, 0.5)}},
    )
    assert limits == [(-0.5, 0.5)]


@pytest.mark.parametrize("contents, error", [
    ("station_id\nnorth\n", "missing 1"),
    ("station_id\nnorth\nnorth\nsouth\n", "duplicate"),
    ("wrong\nnorth\nsouth\n", "station_id column"),
    ('station_id\nnorth\n""\nsouth\n', "empty"),
])
def test_reference_station_order_validation(tmp_path, contents, error):
    path = tmp_path / "order.csv"
    path.write_text(contents)
    with pytest.raises(ValueError, match=error):
        maps._reference_line_station_ids(["south", "north"], path)


def test_reference_map_has_opaque_white_background(tmp_path, monkeypatch):
    coords = pd.DataFrame({"lat": [0.], "lon": [1.]}, index=["s"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_savefig = Figure.savefig

    def save(fig, *args, **kwargs):
        image = BytesIO()
        original_savefig(fig, image, format="png", **kwargs)
        image.seek(0)
        pixels = plt.imread(image, format="png")
        np.testing.assert_array_equal(pixels[0, 0], [1., 1., 1., 1.])
        assert np.all(pixels[..., 3] == 1.)
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", save)
    scores = {"s": {"A": {"rmse": 1., "count": 1}, "B": {"rmse": 2., "count": 1}}}
    maps.plot_score_maps_vs_ref(scores, ["A", "B"], {"A": "a", "B": "b"},
                                tmp_path, score_ids=["rmse"])


@pytest.mark.parametrize("experiment", ["twl", "surge", "surge_daily_max", "tide", "surge_flt_lowfreq"])
@pytest.mark.parametrize("vs_ref", [False, True])
def test_surgemip_rmse_and_sigma_colorbar_limits(tmp_path, monkeypatch, experiment, vs_ref):
    module = import_module(f"surge_validation.experiments.surgemip.{experiment}")
    captured_options = {}
    monkeypatch.setattr(module.io_manager, "get_station_id_intersect", lambda paths: [])
    monkeypatch.setattr(module, "compare_forecast",
                        lambda **kwargs: captured_options.update(kwargs["options"]))
    monkeypatch.setattr(module.default_params, "vname_to_limits", {})
    module.fc(station_dict={}, st_date=datetime(2013, 1, 1), en_date=datetime(2018, 12, 31))
    captured_options.pop("b2b_station_order_file")

    coords = pd.DataFrame({"lat": [0.], "lon": [1.]}, index=["s"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    original_scatter = GeoAxes.scatter
    calls = []

    def capture(ax, *args, **kwargs):
        calls.append((kwargs["norm"].boundaries.copy(), kwargs["c"], kwargs["cmap"]))
        return original_scatter(ax, *args, **kwargs)

    monkeypatch.setattr(GeoAxes, "scatter", capture)
    scores = {"s": {"A": {"rmse": 1.5, "sigma": 1.4, "count": 1},
                    "B": {"rmse": 0.1, "sigma": 0.1, "count": 1}}}
    fn = maps.plot_score_maps_vs_ref if vs_ref else maps.plot_score_maps
    fn(scores, ["A", "B"], {"A": "a", "B": "b"}, tmp_path,
       score_ids=["rmse", "sigma"], plot_params=captured_options)

    ncols = 2 if vs_ref else 3
    for row in range(2):
        absolute = calls[row * ncols]
        diff = calls[row * ncols + ncols - 1]
        assert absolute[0][[0, -1]] == pytest.approx([0, 0.5 if vs_ref else 1])
        assert absolute[1][0] > 1
        assert diff[0][[0, -1]] == pytest.approx([-0.5, 0.5])
        assert diff[1][0] <= -0.5
        assert (len(diff[0]) - 1) % 2 == 1
        np.testing.assert_allclose(diff[2](0.5)[:3], [1, 1, 1], atol=0.01)


def test_all_score_maps_share_marker_and_land_styling(tmp_path, monkeypatch):
    """Same markers and gray land everywhere: no coastlines, alpha 0.7, no edge."""
    import cartopy.feature

    coords = pd.DataFrame({"lat": [10., -20.], "lon": [10., 20.]}, index=["n", "s"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    coastlines, features, scatters = [], [], []
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: coastlines.append(kwargs))
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)

    def record_feature(category, name, scale, **kwargs):
        features.append((category, name, kwargs))

    monkeypatch.setattr(cartopy.feature, "NaturalEarthFeature", record_feature)
    original_scatter = GeoAxes.scatter

    def capture(ax, *args, **kwargs):
        scatters.append(kwargs)
        return original_scatter(ax, *args, **kwargs)

    monkeypatch.setattr(GeoAxes, "scatter", capture)

    labels, data_paths = ["A", "B"], {"A": "a", "B": "b"}
    scores = {"n": {"A": {"rmse": 0.1, "count": 1}, "B": {"rmse": 0.2, "count": 1}},
              "s": {"A": {"rmse": 0.3, "count": 1}, "B": {"rmse": 0.15, "count": 1}}}

    maps.plot_score_maps(scores, labels, data_paths, tmp_path, score_ids=["rmse"])
    maps.plot_score_maps_vs_ref(scores, labels, data_paths, tmp_path,
                                ref_label="A", score_ids=["rmse"])
    maps.plot_best_model_maps(scores, labels, data_paths, tmp_path, score_ids=["rmse"])

    assert coastlines == []
    assert {name for _, name, _ in features} == {"land"}
    assert all(kwargs == {"facecolor": maps.SCORE_MAP_LAND_COLOR, "edgecolor": "none"}
               for _, _, kwargs in features)
    assert scatters
    for kwargs in scatters:
        assert kwargs["alpha"] == maps.SCORE_MAP_ALPHA == 0.7
        assert kwargs["edgecolors"] == maps.SCORE_MAP_EDGE_COLOR == "none"
        assert kwargs["s"] == maps.SCORE_MAP_MARKER_SIZE == 15


def test_vs_ref_lines_are_translucent_like_the_markers(tmp_path, monkeypatch):
    coords = pd.DataFrame({"lat": [10., -20.], "lon": [10., 20.]}, index=["n", "s"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    scores = {"n": {"A": {"rmse": 0.1, "count": 1}, "B": {"rmse": 0.2, "count": 1}},
              "s": {"A": {"rmse": 0.3, "count": 1}, "B": {"rmse": 0.15, "count": 1}}}
    captured = []
    original_savefig = Figure.savefig

    def save(fig, *args, **kwargs):
        captured.append(fig)
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", save)
    maps.plot_score_maps_vs_ref(scores, ["A", "B"], {"A": "a", "B": "b"}, tmp_path,
                                ref_label="A", score_ids=["rmse"])
    line_axes = [ax for ax in captured[0].axes if ax.get_xlabel().startswith("Station index")]
    assert len(line_axes) == 1
    lines = [line for line in line_axes[0].lines if not line.get_label().startswith("_")]
    assert [line.get_label() for line in lines] == ["B"]
    assert [line.get_alpha() for line in lines] == [maps.SCORE_MAP_ALPHA]


def test_all_maps_write_opaque_png(tmp_path, monkeypatch):
    """Maps are raster now: png, white background, no alpha channel to knock out."""
    coords = pd.DataFrame({"lat": [10., -20.], "lon": [10., 20.]}, index=["n", "s"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    labels, data_paths = ["A", "B"], {"A": "a", "B": "b"}
    scores = {"n": {"A": {"rmse": 0.1, "count": 1}, "B": {"rmse": 0.2, "count": 1}},
              "s": {"A": {"rmse": 0.3, "count": 1}, "B": {"rmse": 0.15, "count": 1}}}

    maps.plot_score_maps(scores, labels, data_paths, tmp_path, score_ids=["rmse"])
    maps.plot_score_maps_vs_ref(scores, labels, data_paths, tmp_path,
                                ref_label="A", score_ids=["rmse"])
    maps.plot_best_model_maps(scores, labels, data_paths, tmp_path, score_ids=["rmse"])

    pngs = sorted(path.name for path in tmp_path.iterdir() if path.suffix == ".png")
    assert pngs == ["map_best_model_rmse.png", "map_scores_rmse.png",
                    "map_scores_vs_ref_rmse.png"]
    for path in tmp_path.glob("*.png"):
        pixels = plt.imread(path)
        assert pixels.shape[-1] == 4
        np.testing.assert_array_equal(pixels[..., 3], np.ones(pixels.shape[:2]))
        np.testing.assert_array_equal(pixels[0, 0, :3], np.ones(3))


def test_diverging_score_colorbars_are_centred_on_zero(tmp_path, monkeypatch):
    """mePmO clevs run -0.255..+0.245; a diverging ramp must not favour either sign."""
    coords = pd.DataFrame({"lat": [10., -20.], "lon": [10., 20.]}, index=["n", "s"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)
    boundaries = []
    original_scatter = GeoAxes.scatter

    def capture(ax, *args, **kwargs):
        boundaries.append(np.asarray(kwargs["norm"].boundaries, float))
        return original_scatter(ax, *args, **kwargs)

    monkeypatch.setattr(GeoAxes, "scatter", capture)
    labels, data_paths = ["A", "B"], {"A": "a", "B": "b"}
    scores = {"n": {"A": {"mePmO": 0.01, "rmse": 0.1, "count": 1},
                    "B": {"mePmO": -0.02, "rmse": 0.2, "count": 1}},
              "s": {"A": {"mePmO": 0.03, "rmse": 0.3, "count": 1},
                    "B": {"mePmO": -0.04, "rmse": 0.15, "count": 1}}}

    maps.plot_score_maps(scores, labels, data_paths, tmp_path, score_ids=["mePmO"])
    assert len(boundaries) == 3  # two models plus the difference column
    for levels in boundaries:
        assert np.isclose(levels[0], -levels[-1])
        assert np.isclose(levels.sum(), 0.0)
    assert boundaries[0][0] == pytest.approx(-0.255)  # widened to match the wider half

    boundaries.clear()
    maps.plot_score_maps(scores, labels, data_paths, tmp_path, score_ids=["rmse"])
    # a magnitude keeps its zero-based scale
    assert all(levels[0] == 0.0 for levels in boundaries[:2])
    assert np.isclose(boundaries[2][0], -boundaries[2][-1])  # but the difference does not


def test_every_score_map_panel_has_its_own_colorbar(tmp_path, monkeypatch):
    """Each panel carries a scale, so no reader has to guess which column a
    colorbar belongs to."""
    labels = ["ECCC_GDSPS (SURGE)", "UND-ANL_GADCIRC-btp (SURGE)", "GTSM (SURGE)"]
    coords = pd.DataFrame({"lat": [45., 50.], "lon": [-60., -5.]},
                          index=["station_a", "station_b"])
    monkeypatch.setattr(maps, "get_stid_to_coord_mapping", lambda data_path: coords)
    monkeypatch.setattr(GeoAxes, "coastlines", lambda *args, **kwargs: None)
    monkeypatch.setattr(GeoAxes, "add_feature", lambda *args, **kwargs: None)

    visible, map_heights = [], []
    original_savefig = Figure.savefig

    def check(fig, *args, **kwargs):
        fig.canvas.draw()
        geo = [ax for ax in fig.axes if isinstance(ax, GeoAxes)]
        map_heights.extend(ax.get_position().height for ax in geo)
        # plot_score_maps has no line panels, so whatever is left over is a colorbar
        visible.extend(ax for ax in fig.axes if not isinstance(ax, GeoAxes) and ax.get_visible())
        return original_savefig(fig, *args, **kwargs)

    monkeypatch.setattr(Figure, "savefig", check)
    scores = {"station_a": {label: {"rmse": 0.1, "count": 1} for label in labels},
              "station_b": {label: {"rmse": 0.2, "count": 1} for label in labels}}
    maps.plot_score_maps(scores, labels, {label: label for label in labels}, tmp_path,
                         score_ids=["rmse"], plot_params={"score_map_figsize": (12, 8)})

    # 3 model panels + 1 difference panel, each with a colorbar of its own
    assert len(visible) == len(labels) + 1
    # append_axes reserves the space either way, so the rows stay aligned
    assert max(map_heights) - min(map_heights) < 1e-9
