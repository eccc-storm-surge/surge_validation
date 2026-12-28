"""
= SURGEMIP daily max surge comparison =
"""
import logging
from pathlib import Path

from cartopy.crs import Robinson

from surge_validation import io_manager
from surge_validation.config import default_params
from datetime import datetime
import numpy as np
import pandas as pd

from surge_validation.config.default_params import OptionNames
from surge_validation.experiments.validation_experiment_base import compare_forecast

from surge_validation.utils import log_utils


# generalized plotting to several simulations
def fc(station_dict=default_params.station_dict,
       st_date=None,
       en_date=None, exp_id="NOT_SET"):

    # img_dir = Path(f"data/plots/{label}_{datetime.utcnow():%Y%m%d%H%M}")
    inp_data_root = Path("/home/olh001/Python/surgemip/data/loadprogs/SURGEMIP_SURGE_DAILYMAX/")

    st_s = f"{st_date:%Y%m%d%H}"
    en_s = f"{en_date:%Y%m%d%H}"

    label = f"{exp_id}_{st_s}_{en_s}_V9"
    img_dir = Path(f"data/plots/surgemip/{label}")

    ref_label = "ECCC_GDSPS (Surge)"

    exp_id_to_path = {
        ref_label: inp_data_root / "merged_ECCC_GDSPS_2013-2018.dat",
        "UND-ANL_GADCIRC-btp (Surge)": inp_data_root / "merged_UND-ANL_GADCIRC-btp_2013-2018.dat",
        "GOOGLE-50KM (Surge)": inp_data_root / "merged_GOOGLE_50KM_PREDICTIONS_2013-2018.dat",
        "GTSM (Surge)": inp_data_root / "merged_GTSM_2013-2018.dat",
        "IHCantabria (Surge)": inp_data_root / "merged_IHCantabria_2013-2018.dat",
        "IHCantabria_ADCIRC (Surge)": inp_data_root / "merged_IHCantabria_ADCIRC_2013-2018.dat",
        "JRC (Surge)": inp_data_root / "merged_JRC_2013-2018.dat" # keep this last for consistency with the order of the other experiments
        # ("ECCC_GDSPS_nofilt (Surge)", inp_data_root / "merged_ECCC_GDSPS_nofilt_2013-2018.dat"),
    }

    exp_id_labels = list(exp_id_to_path)

    b2b_nhours = {
        lbl: 1 for lbl in exp_id_labels
    }

    score_plots_params = {
        "forecast_hour_tick_multiplier": 24,
        "max_lead_hour": 240,
        "min_lead_hour": 0,
        "agg_hours": [0, 12],
        "single_panel_figsize": (7.5, 5.5),
        "do_subplots_per_station": True
    }

    # seasonal plots are off: keep the definition here for reference
    # b2b_split_seasons = {
    #     f"{t:%b}": (t.month, ) for t in pd.date_range(st_date, en_date, freq="ME")
    # }

    b2b_split_seasons = {}

    options = {
        "b2b_ref_label": ref_label,
        "b2b_station_order_file": "config/sorted_GESLA.csv",
        "plot_best_model_maps": True,
        # per-station panel under the pie and the winner map
        "best_model_line_panel": {},
        "do_full_forecast_timeseries": False,
        "calculate_scores": False,
        # the per-station plots are already current; only the maps changed
        "overwrite_station_plots": False,
        "do_b2b_timeseries": True,
        "b2b_timeseries_min_dt": pd.Timedelta(hours=24),
        "b2b_split_seasons": b2b_split_seasons,
        "score_map_figsize": (25, 10),
        "score_map_colorbar_fraction": "8%",
        "score_map_projection":  Robinson(),
        "score_map_colorbar_position": "bottom",
        "score_map_clevs": {
            "rmse": np.linspace(0, 1, 11),
            "rmse_diff": np.linspace(-0.5, 0.5, 22),
            "sigma": np.linspace(0, 1, 11),
            "sigma_diff": np.linspace(-0.5, 0.5, 22),
        },
        "score_map_ref_clevs": {
            "rmse": np.linspace(0, 0.5, 11),
            "sigma": np.linspace(0, 0.5, 11),
        },
        "plot_spectra": False,
        "plot_tide_constituents": False,
        # number of forecasts to ignore to avoid transients from filtering
        OptionNames.IGNORE_EDGE_FORECASTS: {
            "beg": 0,
            "end": 0
        },
        "nprocs": 10,
        # Annual sum of absolute errors for matched extreme events.
        # remove b2b_annual_extremes key to disable comparison of extremes
        "b2b_annual_extremes": {
            "n_extremes_per_year": 3,
            "extreme_types": ["min", "max"],
            "max_event_duration": pd.Timedelta(hours=24),
            "plot_per_station": True,
        }
    }

    default_params.vname_to_limits = {
        "stde": None,
        "gamma": None,
        "stde_obs": None,
        "gamma_varobsallvhour": None,
        "mean_error_PmO": None, 
        "rmse": None
    }

    # select only stations existing in both data files
    stid_list = io_manager.get_station_id_intersect(
        exp_id_to_path
    )
    station_dict = {sid: sname for sid, sname in station_dict.items() if sid in stid_list}

    print(f"Retained {len(station_dict) = } common stations for analysis.")

    compare_forecast(station_dict=station_dict, exp_id_to_path=exp_id_to_path,
                     exp_id_list=exp_id_labels,
                     img_dir=img_dir, qq_lead_hour_range=range(12, 12, 12),
                     b2b_nhours=b2b_nhours,
                     score_plots_params=score_plots_params,
                     options=options, st_time=st_date, en_time=en_date,
                     b2b_cutoff_hours=None)


def main():
   
    st_date = datetime(2013, 1, 1)
    en_date = datetime(2018, 12, 31)

    EXP_ID = "SURGEMIP_SURGE_DAILY_MAX_GLOBAL"

    logger = log_utils.get_logger(__name__)
    logger.info("Running %s for %s -- %s", EXP_ID, st_date, en_date)

    # obs_file = Path("/home/olh001/Python/obs_to_grid_mapping/gdsps/gdsps_global_uhslc_bathy65ts.obs")
    obs_file = Path("/home/olh001/Python/surgemip/data/obs/gesla3_surgemip.obs")
    station_dict = io_manager.read_station_dict_from_obs(obs_file)

    # station_dict = OrderedDict([(k, v) for k, v in list(station_dict.items())[:5]])

    # station_dict = OrderedDict([(k, station_dict[k]) for k in ["174", "370"]])
    ignore = [
    ]
    
    station_dict = {k: v for k, v in list(station_dict.items()) if k not in ignore}

   
    # evaluation entry point
    fc(station_dict=station_dict, 
       st_date=st_date, 
       en_date=en_date,
       exp_id=EXP_ID)


if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG)
    main()
