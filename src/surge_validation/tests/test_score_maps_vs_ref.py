import matplotlib
matplotlib.use("Agg")

from io import BytesIO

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

    assert title_groups[0].startswith(f"ref = {labels[0]}\n")
    for label, title in zip(labels[1:], title_groups[1:len(labels)]):
        assert title.startswith(fr"$\Delta$[{label} - ref]" + "\n")
    assert (tmp_path / "map_scores_vs_ref_rmse-sigma.pdf").is_file()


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

    def save(fig, *args, **kwargs):
        axes = [ax for ax in fig.axes if type(ax) is Axes and ax.get_xlabel().startswith("Station index")]
        assert len(axes) == 1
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
