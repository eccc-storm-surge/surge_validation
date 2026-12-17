import matplotlib
matplotlib.use("Agg")

import pandas as pd
import pytest

from surge_validation import io_manager, plot_timeseries_per_station as plots
from surge_validation.extremes import annual_extreme_events as extremes
from surge_validation.spectral_plots import plot_power_spectra
from surge_validation.tidal_constituents import ttide_plot_amplitudes_and_phases_at_stations as tide_plots
from surge_validation.utils.bokeh_plots import time_series


@pytest.fixture
def station_data():
    times = pd.date_range("2020-01-01", periods=4, freq="D")
    return pd.DataFrame({
        io_manager.STID_COL_NAME: ["s"] * 4,
        io_manager.TIME_COL_NAME: times,
        io_manager.VALIDH_COL_NAME: [0] * 4,
        io_manager.OBS_COL_NAME: [1., 2., 4., 3.],
        "mod": [1., 1., 3., 5.],
    })


def test_existing_static_plot_keeps_file_and_recomputes_scores_and_extremes(tmp_path, station_data):
    kwargs = {
        "station_dict": {"s": "Station"},
        "model_label_list": ["model"],
        "model_colors": ["blue"],
        "run_freq_hours": 1,
        "options": {"b2b_annual_extremes": {
            "n_extremes_per_year": 1,
            "extreme_types": ["max"],
            "max_event_duration": pd.Timedelta(hours=24),
        }},
    }
    times = station_data[io_manager.TIME_COL_NAME]
    original_scores, original_extremes = plots.plot_time_series_for_station_many_models(
        [station_data], "s", times.min(), times.max(), tmp_path, **kwargs)
    img = tmp_path / "static" / "s_Station.png"
    img.write_bytes(b"existing")

    scores, annual = plots.plot_time_series_for_station_many_models(
        [station_data], "s", times.min(), times.max(), tmp_path, **kwargs)
    assert img.read_bytes() == b"existing"
    assert scores == original_scores
    assert annual == original_extremes

    changed = station_data.copy()
    changed["mod"] += 1
    scores, _ = plots.plot_time_series_for_station_many_models(
        [changed], "s", times.min(), times.max(), tmp_path, **kwargs)
    assert scores["model"]["rmse"] != original_scores["model"]["rmse"]
    assert img.read_bytes() == b"existing"

    kwargs["options"]["overwrite_station_plots"] = True
    plots.plot_time_series_for_station_many_models(
        [changed], "s", times.min(), times.max(), tmp_path, **kwargs)
    assert img.read_bytes().startswith(b"\x89PNG")


def test_annual_station_plots_regenerate_only_missing_or_empty(tmp_path):
    times = pd.date_range("2020-01-01", periods=3, freq="2D")
    series = {"obs": pd.Series([1., 3., 2.], index=times),
              "model": pd.Series([2., 2., 2.], index=times)}
    options = {"n_extremes_per_year": 1, "extreme_types": ["min", "max"],
               "max_event_duration": pd.Timedelta(hours=24)}
    (tmp_path / "s_max.png").write_bytes(b"preserve")
    (tmp_path / "s_min.png").touch()
    result = extremes.plot_annual_extremes(series, "s", "Station", {"model": "blue"}, options, tmp_path)
    assert result["model"][2020]["max"] == pytest.approx(1.)
    assert (tmp_path / "s_max.png").read_bytes() == b"preserve"
    assert (tmp_path / "s_min.png").read_bytes().startswith(b"\x89PNG")


def test_existing_interactive_and_spectrum_are_not_rebuilt(tmp_path, monkeypatch):
    html = tmp_path / "interactive" / "s_Station.html"
    html.parent.mkdir()
    html.write_text("existing")
    time_series.plot_time_series_for_station_many_models(
        [], "s", img_dir=tmp_path, station_dict={"s": "Station"})
    assert html.read_text() == "existing"

    spectrum = tmp_path / "spectra" / "s_Station_csd.png"
    spectrum.parent.mkdir()
    spectrum.write_bytes(b"existing")
    monkeypatch.setattr(plot_power_spectra.signal, "csd",
                        lambda *args, **kwargs: pytest.fail("Existing plot was recalculated"))
    plot_power_spectra.plot_using_cross_spectra(
        {"model": {"s": pd.DataFrame()}}, spectrum.parent, {"model": "blue"},
        station_dict={"s": "Station"})
    assert spectrum.read_bytes() == b"existing"


def test_existing_bias_plot_keeps_file_and_recomputes_scores(tmp_path, station_data):
    kwargs = {"station_dict": {"s": "Station"}, "model_label_list": ["model"],
              "model_colors": ["blue"], "run_freq_hours": 1}
    original = plots.plot_bias_time_series_for_station_many_models(
        [station_data], "s", img_dir=tmp_path, **kwargs)
    img = tmp_path / "bias_s_Station.png"
    img.write_bytes(b"existing")
    scores = plots.plot_bias_time_series_for_station_many_models(
        [station_data], "s", img_dir=tmp_path, **kwargs)
    assert img.read_bytes() == b"existing"
    assert scores == original


def test_existing_tide_station_plot_still_contributes_to_summary(tmp_path, monkeypatch):
    img = tmp_path / "s_Station.png"
    img.write_bytes(b"existing")
    df = pd.DataFrame({"lat": [45.], "lon": [-60.], "obs": [1.], "mod": [1.]})
    props = pd.DataFrame({"amp": [1.]}, index=["M2"])
    monkeypatch.setattr(tide_plots, "calc_tides_spectra", lambda *args, **kwargs: props)
    summary = {}
    monkeypatch.setattr(tide_plots, "plot_tide_error_summary_html",
                        lambda path, values, **kwargs: summary.update(values))
    monkeypatch.setattr(tide_plots.plt, "figure",
                        lambda *args, **kwargs: pytest.fail("Existing tide plot was redrawn"))

    tide_plots.plot_ttide_tide_spectra(
        {"model": {"s": df}}, tmp_path, {"model": "blue"}, station_dict={"s": "Station"})
    assert img.read_bytes() == b"existing"
    assert "model" in summary["s"]
    assert io_manager.OBS_COL_NAME in summary["s"]
