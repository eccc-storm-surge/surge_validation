import logging
from collections import OrderedDict
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.gridspec import GridSpec
from matplotlib.lines import Line2D

from surge_validation import io_manager
from surge_validation.config import default_params
import numpy as np

from surge_validation.utils.bokeh_plots import time_series
from concurrent.futures import ProcessPoolExecutor
from surge_validation.utils.strutils import stname_to_fname2
from surge_validation.utils.station_plots import should_plot_station

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)


def plot_time_series_for_station_all(twl_obs, swl, st_id: str,
                                     st_time, en_time, img_dir, 
                                     station_dict=default_params.station_dict, options=None):
    img_file = img_dir / f"{st_id:05d}.png"
    if not should_plot_station(img_file, options):
        return
    time_points = []
    dt = timedelta(hours=1)
    d = st_time
    while d <= en_time:
        time_points.append(d)
        d += dt

    twl_sel = dict(list(twl_obs.groupby("station_id")))[st_id]
    twl_sel.set_index(io_manager.TIME_COL_NAME, inplace=True)
    twl_sel = twl_sel.reindex(time_points)

    # Plot total water level
    axes = twl_sel.plot(subplots=True,
                        y=["obs", ],
                        label=[r"$\eta_{obs}$", ],
                        color="k",
                        legend=True, lw=0.5, figsize=(8, 6))

    # detided data
    st_sel = dict(list(swl.groupby("station_id")))[st_id]

    st_sel["do"] = [tv - timedelta(hours=int(hv)) for tv, hv in
                    zip(st_sel[io_manager.TIME_COL_NAME], st_sel[io_manager.VALIDH_COL_NAME])]

    st_sel.sort_values(["do", io_manager.VALIDH_COL_NAME], inplace=True)

    # st_sel = st_sel.drop_duplicates(io_manager.TIME_COL_NAME)
    #
    # st_sel.set_index(io_manager.TIME_COL_NAME, inplace=True)
    # st_sel = st_sel.reindex(time_points)
    #
    # st_sel.sort_values(io_manager.TIME_COL_NAME, inplace=True)

    st_sel.groupby("do").head(23).plot(x=io_manager.TIME_COL_NAME, y=["mod", "obs"],
                                       label=[r"$\eta_{S}$", r"$\eta_{obs} - \eta_{TD}$"],
                                       ax=axes[0], color=["r", "k"], legend=False)

    # st_sel.plot(y=["obs", ], exp_label=[r"$\eta_{obs} - \eta_{TD}$", ], ax=axes[0], color="r")
    # st_sel.plot(y=["mod", ], exp_label=[r"$\eta_{S}$", ], ax=axes[0], color="b")

    axes[0].set_xlim(st_time, en_time)
    # axes[0].legend(title=station_dict[st_id])

    plt.savefig(img_file, dpi=300, bbox_inches="tight")
    plt.close(axes[0].figure)


def plot_time_series_for_station(twl_obs, swl, st_id,
                                 st_time, en_time, img_dir, 
                                 station_dict=default_params.station_dict, sim_start_freq_hours=24,
                                 options=None):
    img_file = img_dir / f"{st_id:05d}.png"
    if not should_plot_station(img_file, options):
        return

    fig = plt.figure(figsize=(8, 6))
    axes = [fig.gca()]

    # detided data
    st_sel = dict(list(swl.groupby("station_id")))[st_id]

    st_sel = st_sel[st_sel[io_manager.VALIDH_COL_NAME] <= sim_start_freq_hours]
    st_sel.sort_values(io_manager.VALIDH_COL_NAME, inplace=True)

    g = st_sel.set_index(io_manager.TIME_COL_NAME)
    g.resample("1H").asfreq().plot(y=["mod", "obs"],
                                   label=[r"$\eta_{S}$", r"$\eta_{obs} - \eta_{T}$"],
                                   ax=axes[0], color=["r", "k"], legend=False)

    axes[0].set_xlim(st_time, en_time)
    axes[0].legend(title=station_dict[st_id], handles=[
        Line2D([0], [0], color="k", label=r"$\eta_{obs} - \eta_{T}$"),
        Line2D([0], [0], color="r", label=r"$\eta_{S}$")
    ])

    plt.savefig(img_file, dpi=300, bbox_inches="tight")
    plt.close(axes[0].figure)


def plot_diff_time_series_for_station(swl, st_id,
                                      st_time, en_time, img_dir, 
                                      sim_start_freq_hours=24, station_dict=default_params.station_dict,
                                      options=None):
    """
    

    Args:
        swl (pd.DataFrame): data
        st_id (str): _description_
        st_time (datetime): _description_
        en_time (datetime): _description_
        img_dir (pathlib.Path): _description_
        sim_start_freq_hours (int, optional): _description_. Defaults to 24.
        station_dict (_type_, optional): _description_. Defaults to default_params.station_dict.
    """
    if img_dir is None:
        img_dir = Path(".")

    img_file = img_dir / f"diff_{st_id:05d}.png"
    if not should_plot_station(img_file, options):
        return

    fig = plt.figure(figsize=(8, 6))
    axes = [fig.gca()]


    # detided data
    st_sel = dict(list(swl.groupby("station_id")))[st_id]

    st_sel = st_sel[st_sel[io_manager.VALIDH_COL_NAME] <= sim_start_freq_hours]
    st_sel.sort_values(io_manager.VALIDH_COL_NAME, inplace=True)
    g = st_sel.set_index(io_manager.TIME_COL_NAME)
    g["diff"] = g["obs"][:] - g["mod"][:]

    label = r"$\eta_{obs} - \eta_{T} - \eta_{S}$"
    g.resample("1H").asfreq().plot(y="diff",
                                   label=label,
                                   ax=axes[0],
                                   color="k",
                                   legend=False)

    axes[0].set_xlim(st_time, en_time)
    axes[0].legend(title=station_dict[st_id], handles=[
        Line2D([0], [0], color="k", label=label),
    ])

    plt.savefig(img_file, dpi=300, bbox_inches="tight")
    plt.close(axes[0].figure)


def plot_time_series_for_station_many_models(swl_list, st_id, 
                                             st_time, en_time, img_dir,
                                             station_dict=default_params.station_dict,
                                             model_label_list=(),
                                             model_colors=("b", "r"),
                                             run_freq_hours=6, ylim=None, linewidth=1, member_id="",
                                             remove_ndays_mean=None, min_valid_hour=0, options={}):
    """
    :param remove_ndays_mean: before plotting n-day mean is removed (rolling)
    :param swl_list:
    :param st_id:
    :param station_dict:
    :param st_time:
    :param en_time:
    :param img_dir:
    :param model_label_list:
    :param model_colors:
    :param run_freq_hours:
    :param ylim:
    :param linewidth:
    :param member_id:
    :return: a dictionary of {label: {gamma2: value, sigma: value}}
    """
    
    assert len(swl_list) == len(model_label_list), \
        "Number of model labels does not correspond to the number of data sources"

    obs_rel_difference_max = 1 # i.e. not more than 100 percent

    plot_file_format = options.get("plot_file_format", "png")
    img_file = Path(img_dir or ".") / "static" / f"{st_id}_{stname_to_fname2(station_dict[st_id])}.{plot_file_format}"
    render = should_plot_station(img_file, options)

    if isinstance(run_freq_hours, int):
        run_freq_hours = {label: run_freq_hours for label in model_label_list}
    
    model_label_to_color = OrderedDict(zip(model_label_list, model_colors))
    model_label_to_series = OrderedDict()

    # Select and plot obs on top of the model data
    st_sel_obs_prev = None
    model_label_prev = None
    st_sel_obs = None
    for swl, model_label in zip(swl_list, model_label_list):
        st_sel_obs = swl[swl[io_manager.STID_COL_NAME] == st_id].copy()
        st_sel_obs = st_sel_obs[st_sel_obs[io_manager.VALIDH_COL_NAME] < run_freq_hours[model_label]]
        st_sel_obs = st_sel_obs[st_sel_obs[io_manager.VALIDH_COL_NAME] >= min_valid_hour]

        st_sel_obs.sort_values([io_manager.TIME_COL_NAME, io_manager.VALIDH_COL_NAME], inplace=True)
        st_sel_obs.drop_duplicates(subset=io_manager.TIME_COL_NAME, keep="last", inplace=True)
        st_sel_obs.set_index(io_manager.TIME_COL_NAME, inplace=True)
        st_sel_obs = st_sel_obs[io_manager.OBS_COL_NAME]

        if st_sel_obs_prev is not None:
            # check if compared obs are not to different
            delta = (st_sel_obs - st_sel_obs_prev).map(lambda x: abs(x)).max()
            delta_rel = delta / (st_sel_obs + st_sel_obs_prev).map(lambda x: 0.5 * abs(x)).max()

            if delta_rel > obs_rel_difference_max:
                print(f"WARNING: Observations for {model_label} and {model_label_prev}"
                      f" are too different (delta={delta}; delta_rel={delta_rel}; delta_rel_max_allowed={obs_rel_difference_max}), "
                       " line plots might be misleading")

            st_sel_obs = st_sel_obs_prev.combine_first(st_sel_obs)

        st_sel_obs_prev = st_sel_obs
        model_label_prev = model_label


    if st_sel_obs is None or len(st_sel_obs) == 0:
        print(f"No obs data for {st_id}, skipping it.")
        return {}, {}

    if render:
        fig = plt.figure(figsize=options.get("b2b_timeseries_figsize", (13.5, 6)), dpi=96)
        axes = [fig.gca()]

    for swl, model_label, model_color in zip(swl_list, model_label_list, model_colors):
        st_sel_mod = swl[swl[io_manager.STID_COL_NAME] == st_id].copy()
        st_sel_mod = st_sel_mod[st_sel_mod[io_manager.VALIDH_COL_NAME] >= min_valid_hour]
        st_sel_mod = st_sel_mod[st_sel_mod[io_manager.VALIDH_COL_NAME] < run_freq_hours[model_label]]

        st_sel_mod.sort_values([io_manager.TIME_COL_NAME, 
                                io_manager.VALIDH_COL_NAME], inplace=True)
        # st_sel_mod.drop_duplicates(subset=io_manager.TIME_COL_NAME, keep="last", inplace=True)

        if len(st_sel_mod) == 0:
            print(f"No model data for {st_id} for {model_label = }, skipping")
            continue

        
        st_sel_mod.set_index(io_manager.TIME_COL_NAME, inplace=True)
        dups = st_sel_mod[st_sel_mod.index.duplicated()]
        if len(dups) > 0:
            print("\n duplicalted dates \n %s", 
                         st_sel_mod[st_sel_mod.index.duplicated()])
        to_plot = st_sel_mod["mod" + member_id]

        if remove_ndays_mean is not None:
            to_plot = to_plot - to_plot.rolling(timedelta(days=remove_ndays_mean)).mean()

        if render:
            to_plot.plot(ax=axes[0], color=model_color,
                         legend=False,
                         grid=True, linewidth=linewidth)

        model_label_to_series[model_label] = to_plot

    # remove n-day rolling mean
    if remove_ndays_mean is not None:
        to_plot = st_sel_obs - st_sel_obs.rolling(timedelta(days=remove_ndays_mean)).mean()
    else:
        to_plot = st_sel_obs

    if render:
        to_plot.plot(ax=axes[0], color=["k"], legend=False, linewidth=linewidth)
    model_label_to_series["obs"] = st_sel_obs

    label_to_year_to_extreme = {}
    if "b2b_annual_extremes" in options:
        from surge_validation.extremes import annual_extreme_events

        extreme_options = options["b2b_annual_extremes"]
        if extreme_options.get("plot_per_station", False):
            label_to_year_to_extreme = annual_extreme_events.plot_annual_extremes(
                model_label_to_series=model_label_to_series, station_id=st_id,
                station_name=station_dict[st_id], options=extreme_options,
                img_dir=img_dir / "extremes", label_to_color=model_label_to_color,
                overwrite=options.get("overwrite_station_plots", False))
        else:
            label_to_year_to_extreme = annual_extreme_events.calculate_annual_extreme_errors(
                model_label_to_series, extreme_options)
        


    if not render:
        return _station_score_table(model_label_to_color, model_label_to_series)[0], label_to_year_to_extreme

    same_mod = len(set(model_label_list)) == 1

    line_obs = Line2D([0], [0], color="k", label="Obs", linewidth=linewidth * 2)
    lines_mod = [
        Line2D([0], [0], color=c, label=f"{model_label}", linewidth=linewidth) for
        c, model_label in zip(model_colors, model_label_list if not same_mod else [model_label_list[0], ])
    ]
    legend_handles = [line_obs, ] + lines_mod

    axes[0].set_xlim(st_time, en_time)
    axes[0].legend(title=station_dict[st_id],
                   handles=legend_handles)
    axes[0].grid(which="minor", linestyle="dashed", linewidth=0.3)
    if ylim is not None:
        axes[0].set_ylim(*ylim)

    print(f"{st_id = }; {len(model_label_to_series) = }")
    label_to_scores = draw_mpl_table(model_label_to_color, model_label_to_series)

    img_file.parent.mkdir(exist_ok=True, parents=True)
    fig.savefig(str(img_file), 
                bbox_inches="tight",
                transparent=False)

    plt.close(fig)
    return label_to_scores, label_to_year_to_extreme


def plot_bias_time_series_for_station_many_models(swl_list, st_id, station_dict=default_params.station_dict,
                                                  st_time=None, en_time=None,
                                                  img_dir: Path = Path("."), model_label_list=(),
                                                  model_colors=("b", "r"),
                                                  run_freq_hours=6, ylim=None, linewidth=1, member_id="",
                                                  remove_ndays_mean=None,
                                                  apply_nd_running_mean=None,
                                                  min_valid_hour=0, **kwargs):
    """
    :param remove_ndays_mean: before plotting n-day mean is removed (rolling)
    :param swl_list:
    :param st_id:
    :param station_dict:
    :param st_time:
    :param en_time:
    :param img_dir:
    :param model_label_list:
    :param model_colors:
    :param run_freq_hours:
    :param ylim:
    :param linewidth:
    :param member_id:
    :param apply_nd_running_mean: None or number of days to apply the running mean
    :return: a dictionary of {label: {gamma2: value, sigma: value}}
    """

    options = kwargs.get("options", {})

    plot_file_format = options.get("plot_file_format", "png")

    if apply_nd_running_mean is None:
        out_img = img_dir / f"bias_{st_id}_{stname_to_fname2(station_dict[st_id])}.{plot_file_format}"
    else:
        out_img = img_dir / f"bias_{st_id}_{stname_to_fname2(station_dict[st_id])}_rollmean{apply_nd_running_mean}d.{plot_file_format}"

    render = should_plot_station(out_img, options)
    if isinstance(run_freq_hours, int):
        run_freq_hours = {label: run_freq_hours for label in model_label_list}

    model_label_to_color = OrderedDict(zip(model_label_list, model_colors))
    model_label_to_series = OrderedDict()

    if render:
        fig = plt.figure(figsize=options.get("b2b_timeseries_figsize", (13.5, 6)), dpi=96)
        axes = [fig.gca()]

    mod_col_name = f"mod{member_id}"
    obs_col_name = "obs"

    st_sel_obs_prev = None
    for swl, model_label, model_color in zip(swl_list, model_label_list, model_colors):
        st_sel_mod = swl[swl[io_manager.STID_COL_NAME] == st_id].copy()
        st_sel_mod = st_sel_mod[st_sel_mod[io_manager.VALIDH_COL_NAME] < run_freq_hours[model_label]]
        st_sel_mod = st_sel_mod[st_sel_mod[io_manager.VALIDH_COL_NAME] >= min_valid_hour]

        st_sel_mod.sort_values([io_manager.TIME_COL_NAME, io_manager.VALIDH_COL_NAME], inplace=True)
        # st_sel_mod.drop_duplicates(subset=io_manager.TIME_COL_NAME, keep="last", inplace=True)

        if len(st_sel_mod) == 0:
            print(f"No model data data for {st_id}, skipping")
            return {}

        st_sel_mod.set_index(io_manager.TIME_COL_NAME, inplace=True)

        if apply_nd_running_mean is not None:
            st_sel_mod = st_sel_mod[[mod_col_name, obs_col_name]].rolling(
                timedelta(days=apply_nd_running_mean)).mean()

        # calculate the bias
        to_plot = st_sel_mod[mod_col_name] - st_sel_mod[obs_col_name]

        if remove_ndays_mean is not None:
            to_plot = to_plot - to_plot.rolling(
                timedelta(days=remove_ndays_mean)).mean()

        if render:
            to_plot.plot(ax=axes[0], color=model_color,
                         legend=False, grid=True, linewidth=linewidth)

        model_label_to_series[model_label] = st_sel_mod[mod_col_name]
        if not obs_col_name in model_label_to_series:
            model_label_to_series[obs_col_name] = st_sel_mod[obs_col_name]
        else:
            model_label_to_series[obs_col_name] = model_label_to_series[obs_col_name].combine_first(
                st_sel_mod[obs_col_name])

    if not render:
        return _station_score_table(model_label_to_color, model_label_to_series)[0]

    same_mod = len(set(model_label_list)) == 1

    lines_mod = [
        Line2D([0], [0], color=c, label=f"{model_label}", linewidth=linewidth) for
        c, model_label in zip(model_colors, model_label_list if not same_mod else [model_label_list[0], ])
    ]
    legend_handles = lines_mod

    axes[0].set_xlim(st_time, en_time)
    axes[0].legend(title=f"Bias (m) at {station_dict[st_id]}",
                   handles=legend_handles)
    axes[0].grid(which="minor", linestyle="dashed", linewidth=0.3)
    if ylim is not None:
        axes[0].set_ylim(*ylim)

    label_to_scores = draw_mpl_table(model_label_to_color, model_label_to_series)

    img_dir.mkdir(exist_ok=True, parents=True)


    fig.savefig(out_img, bbox_inches="tight")
    
    plt.close(fig)
    return label_to_scores


def _station_score_table(lab_to_color: dict, lab_to_series: dict):
    rows = [rk for rk in lab_to_color]
    cell_text = []

    label_to_scores = {}

    obs = lab_to_series["obs"].dropna()

    for lab in rows:
        mod = lab_to_series[lab].copy()

        indices = mod.index.intersection(obs.index)

        mod = mod.loc[indices]
        obs_sel = obs.loc[indices]

        
        ddof = 0 # =1 in MATLAB

        obs_std = obs_sel.std(ddof=ddof) ** 2
        gamma2 = (mod - obs_sel).std(ddof=ddof) ** 2 / obs_std if abs(obs_std) > 0 else np.Inf
        sigma = (mod - obs_sel).std(ddof=ddof)
        corr = mod.corr(obs_sel)

        rmse = np.linalg.norm(mod - obs_sel) / len(mod) ** 0.5

        cell_text.append([f"{gamma2:.2f}", f"{sigma:.4f}", f"{corr:.2f}"])

        label_to_scores[lab] = {"gamma2": gamma2, 
                                "sigma": sigma, 
                                "rmse": rmse,
                                "mePmO": (mod - obs_sel).mean(),
                                "count": len(indices)}

    return label_to_scores, cell_text


def draw_mpl_table(lab_to_color: dict, lab_to_series: dict, ax: Axes | None = None):
    if ax is None:
        ax = plt.gca()

    label_to_scores, cell_text = _station_score_table(lab_to_color, lab_to_series)
    columns = (r"$\gamma^2$", r"$\sigma_{\varepsilon}$", r"corr.")
    rows = [rk for rk in lab_to_color]
    t = ax.table(
        cellText=cell_text,
        rowLabels=rows,
        colLabels=columns,
        loc="top"
    )
    t.scale(1, 1.4)

    return label_to_scores


def plot_time_series_for_station_many_models_one_plot_per_fc(swl_list, st_id, station_dict=default_params.station_dict,
                                                             st_time=None, en_time=None, img_dir=None,
                                                             model_label_list=(), model_colors=("b", "r"),
                                                             ylim=None, linewidth=1, member_id="", options=None):
    # detided data
    st_sel_by_station = swl_list[0][swl_list[0][io_manager.STID_COL_NAME] == st_id]

    if img_dir is None:
        img_dir = Path(".")

    if options is None:
        options = {}

    if len(st_sel_by_station) == 0:
        logger.info(f"No data for {st_id}, skipping")
        return

    plot_freq = timedelta(hours=1)

    # get the tolerance for choosing respective dates of origin
    def __get_do_tolerance(_do_series):
        t = _do_series.sort_values().unique()
        # get total_seconds and divide by 2
        total_seconds = (t[1] - t[0]) / np.timedelta64(1, 's')
        return total_seconds / 2

    # calculate date of origin to identify different forecasts
    do_series = st_sel_by_station[io_manager.TIME_COL_NAME] - st_sel_by_station[io_manager.VALIDH_COL_NAME].map(
        lambda vh: timedelta(hours=vh))
    st_sel_by_station = st_sel_by_station.assign(dateo=do_series)
    st_sel_by_station = st_sel_by_station.sort_values(["dateo", io_manager.TIME_COL_NAME])

    fc_length_counts = st_sel_by_station.groupby("dateo").count()[io_manager.VALIDH_COL_NAME]
    fc_min_length_to_plot = fc_length_counts.max() // 4

    logger.info(f"\n{fc_length_counts.head()}\n")

    gs = GridSpec(nrows=2, ncols=1, hspace=0.4)
    for do, st_sel in st_sel_by_station.groupby("dateo"):
        fmt = options.get(default_params.OptionNames.PLOT_FILE_FMT, "png")
        img_file = img_dir / f"{st_id}_{do:%Y%m%d%H}.{fmt}"
        if not should_plot_station(img_file, options):
            continue

        # don't plot forecasts with almost no data
        if fc_length_counts[do] <= fc_min_length_to_plot:
            logger.info(f"Skipping forecast from {do} for {st_id}, due to lack of data")
            continue

        st_sel = st_sel.sort_values(io_manager.TIME_COL_NAME)
        st_sel = st_sel.set_index(io_manager.TIME_COL_NAME)
        st_sel = st_sel.asfreq(plot_freq)
        if len(st_sel.dropna()) == 0:
            logger.warning(f"No obs data for {st_id} and {do}, skipping it.")
            continue

        fig = plt.figure(figsize=(10, 8), dpi=96)
        axes = [fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0])]

        only_one_model_to_plot = len(set(model_label_list)) == 1

        # complete timeseries
        for swl, model_label, model_color in zip(swl_list, model_label_list, model_colors):
            st_sel_mod = swl[swl[io_manager.STID_COL_NAME] == st_id]

            do_series = st_sel_mod[io_manager.TIME_COL_NAME] - st_sel_mod[io_manager.VALIDH_COL_NAME].map(
                lambda vh: timedelta(hours=vh))
            st_sel_mod = st_sel_mod.assign(dateo=do_series)

            tol = __get_do_tolerance(do_series)
            st_sel_mod = st_sel_mod[(st_sel_mod["dateo"] - do).map(lambda t: abs(t.total_seconds())) < tol]

            st_sel_mod = st_sel_mod.sort_values(io_manager.TIME_COL_NAME)

            logger.debug(f"\nstation: {st_id}, date of origin: {do}, sim label: {model_label},"
                         f" timeseries length: {len(st_sel_mod)}\n")

            if len(st_sel_mod) == 0:
                logger.info(f"No model data data for {st_id}")
                continue

            mod_cols = [c for c in st_sel_mod if c.startswith("mod")]

            st_sel_mod.set_index(io_manager.TIME_COL_NAME, inplace=True)

            if len(mod_cols) > 1:
                # ensemble
                mod_members_to_plot = st_sel_mod[mod_cols]
                median = mod_members_to_plot.median(axis=1).asfreq(plot_freq)
                qmax = mod_members_to_plot.quantile(0.9, axis=1).asfreq(plot_freq)
                qmin = mod_members_to_plot.quantile(0.1, axis=1).asfreq(plot_freq)

                median.plot(ax=axes[0], color=model_color, legend=False, linewidth=linewidth)
                axes[0].fill_between(median.index, qmin, qmax, facecolor=model_color, alpha=0.2)
                qmin.plot(ax=axes[0], color=model_color, legend=False, linewidth=linewidth, style="--")
                qmax.plot(ax=axes[0], color=model_color, legend=False, linewidth=linewidth, style="--")

                # biases for each member
                for m_col in mod_cols:
                    (st_sel_mod.asfreq(plot_freq)[m_col] - st_sel["obs"]).plot(
                        ax=axes[1], color=[model_color, ], legend=False, grid=True,
                        linewidth=linewidth * 0.5)

            else:
                # deterministic
                for m_col in mod_cols:
                    st_sel_mod.asfreq(plot_freq).plot(y=[m_col, ],
                                                      ax=axes[0], color=[model_color, ], legend=False, grid=True,
                                                      linewidth=linewidth)

                    # biases
                    (st_sel_mod.asfreq(plot_freq)[m_col] - st_sel["obs"]).plot(
                        ax=axes[1], color=[model_color, ], legend=False, grid=True,
                        linewidth=linewidth)
                    axes[1].set_title("Bias (mod-obs)")

            # only one system is scored
            if only_one_model_to_plot:
                break

        st_sel.plot(y=["obs"], ax=axes[0], color=["k"], legend=False, linewidth=linewidth * 2.5, zorder=10)

        axes[0].set_title(f"forecast start: {do}")
        # axes[0].set_xlim(st_time, en_time)
        # no xlabel below the first panel
        axes[0].set_xlabel("")

        legend_handles = [Line2D([0], [0], color="k", label=r"Obs", linewidth=linewidth * 2), ] + \
                         [Line2D([0], [0], color=c, label=f"{model_label}", linewidth=linewidth) for c, model_label in
                          zip(model_colors, model_label_list)]

        axes[0].legend(title=station_dict[st_id], handles=legend_handles,
                       loc="upper left", bbox_to_anchor=[1, 1])
        axes[0].grid(which="minor", linestyle="dashed", linewidth=0.3)
        if ylim is not None:
            axes[0].set_ylim(*ylim)

        plt.savefig(img_file,
                    bbox_inches="tight", transparent=True)
        plt.close(axes[0].figure)


def main(station_dict=default_params.station_dict):
    # Plotting period
    st_time = datetime(2018, 6, 1)
    en_time = datetime(2018, 7, 1)

    detiding_plots_dir = Path(f"data/plots/detiding_comparisons/{st_time:%Y%m%d%H}_{en_time:%Y%m%d%H}_chunks2")
    if not detiding_plots_dir.is_dir():
        detiding_plots_dir.mkdir(parents=True, exist_ok=True)

    twl_obs_path = "/home/olh001/MATLAB/detide/data/obs_from_Natacha/Observations/tide_gauge/2018"
    twl = io_manager.read_wl_station_data(twl_obs_path, station_dict=station_dict)

    swl_path = "/home/olh001/MATLAB/detide/data/data_for_scoring_rdsps_parallel_2018042400_2018072000_datefix/surge_rdsps_parallel.dat"
    swl = io_manager.read_wl_station_data(swl_path, station_dict=station_dict)

    logger.debug(swl.head())

    for st_id in default_params.station_dict:
        plot_time_series_for_station(twl, swl, st_id, st_time=st_time, en_time=en_time,
                                     img_dir=detiding_plots_dir)

        plot_diff_time_series_for_station(swl, st_id, st_time=st_time, en_time=en_time,
                                          img_dir=detiding_plots_dir)





def __do_b2b_plots(st_id, swl_list, plots_dir, split_seasons: dict, kwargs: dict):
    """
    plot back to back timeseries for a station st_id and save results to plots_dir.
    return label_to_scores (dict),  {season: {stid: scores}}
    """
    
    print(f"b2b plots for {st_id} ...")
    
    label_to_scores, label_to_year_to_extreme = plot_time_series_for_station_many_models(swl_list, 
                                                                st_id, 
                                                                img_dir=plots_dir, 
                                                                **kwargs)

    time_series.plot_time_series_for_station_many_models(swl_list, 
                                                         st_id, 
                                                         label_to_scores, 
                                                         img_dir=plots_dir,
                                                         **kwargs)

    if len(label_to_scores) == 0:
        return {}, {}, {} 


    

    # plot biases as well
    plot_bias_time_series_for_station_many_models(swl_list, st_id, img_dir=plots_dir / "static_bias", **kwargs)
    plot_bias_time_series_for_station_many_models(swl_list, st_id, img_dir=plots_dir / "static_bias-roll-10d", 
                                                    apply_nd_running_mean=10, **kwargs)

    season_to_station_to_scores = {}

    kwargs_season = kwargs.copy()
    # do seasonal plots if requested
    if split_seasons is not None:

        # don't do annual extremes in the seasonal plots
        kwargs_season["options"] = {
            key: value for key, value in kwargs["options"].items()
            if key != "b2b_annual_extremes"
        }

        # x limits are varying for the seasonal plots
        kwargs_season["st_time"] = None
        kwargs_season["en_time"] = None

        # this approach requires non-overlapping seasons (i.e 2 different seasons cannot contain the same month)
        month_to_season = {}
        for season, months in split_seasons.items():
            for m in months:
                month_to_season[m] = season

        # group by seasons
        season_cols = [swl[io_manager.TIME_COL_NAME].map(lambda t: month_to_season.get(t.month, "unknown_season"))
                        for swl in swl_list]
        swl_list_groups = [swl.groupby(by=season_col) for swl, season_col in zip(swl_list, season_cols)]

        for season, months in split_seasons.items():
            season_to_station_to_scores[season] = {}

            # if any simulation does not have data for a season skip the season completely
            skip_season = False
            for swl_group in swl_list_groups:
                if season not in swl_group.groups.keys() or len(swl_group.get_group(season)) == 0:
                    skip_season = True
                    print(f"Skipping {season} for station {st_id}: no data")
                    break

            if skip_season:
                break

            plots_dir_season = plots_dir / "seasons" / f"{season}"

            plots_dir_season.mkdir(exist_ok=True, parents=True)

            swl_list_season = [swl_group.get_group(season) for swl_group in swl_list_groups]

            scores_for_station, _ = plot_time_series_for_station_many_models(swl_list_season, st_id,
                                                                            img_dir=plots_dir_season,
                                                                            **kwargs_season)
            # if no scores just skip it
            if len(scores_for_station) > 0:
                season_to_station_to_scores[season][st_id] = scores_for_station
    
    return label_to_scores, season_to_station_to_scores, label_to_year_to_extreme



def compare_sims_timeseries_back2back(lbl_to_data: dict, data_colors: dict = {},
                                      plots_dir: Path | None = None,
                                      station_dict=default_params.station_dict, st_time=None, en_time=None,
                                      run_freq_hours=12, linewidth=2,
                                      b2b_cutoff_hours=1000, member_id="",
                                      split_seasons=None,
                                      remove_ndays_mean=None, min_valid_hour=0, options: dict | None = None, 
                                      process_pool: ProcessPoolExecutor = None,
                                      annual_extreme_results: dict | None = None):
    """
    Use for comparing timeseries, more or less general interface
    :param split_seasons: dict {season_label: month_list}
    :param member_id:
    :param run_freq_hours: if dict {data_label: run_freq_hours}
    :param linewidth:
    :param b2b_cutoff_hours: only plot first b2b_cutoff_hours
    :param data_colors:
    :param plots_dir:
    :param station_dict:
    :param st_time:
    :param en_time:
    :return: dictionary of gamma^2 and sigma scores for each station
    """
    
    if options is None:
        options = {}

    if plots_dir is None:
        plots_dir = Path(f"data/plots/detiding_comparisons/{st_time:%Y%m%d%H}_{en_time:%Y%m%d%H}_rdsps_par_vs_opr")

    if not plots_dir.is_dir():
        plots_dir.mkdir(parents=True, exist_ok=True)

    model_labels = [lbl for lbl in lbl_to_data]
    swl_list = [lbl_to_data[lbl] for lbl in model_labels]

    model_colors = [data_colors[label] for label in model_labels]

    if b2b_cutoff_hours is not None:
        if st_time is not None:
            en_time = st_time + timedelta(hours=b2b_cutoff_hours)
        else:
            logger.info(f"st_time={st_time}, b2b_cutoff_hours is ignored!")

    station_scores = {}

    season_to_station_to_scores = {season: {} for season in split_seasons} if split_seasons is not None else dict()

    kwargs = dict(
        st_time=st_time,
        en_time=en_time,
        model_label_list=model_labels,
        model_colors=model_colors,
        run_freq_hours=run_freq_hours,
        linewidth=linewidth,
        station_dict=station_dict,
        member_id=member_id,
        remove_ndays_mean=remove_ndays_mean,
        min_valid_hour=min_valid_hour,
        options=options
    )

    # submit plotting tasks
    fut_dict = {}
    for st_id in station_dict:
        fut = process_pool.submit(__do_b2b_plots, 
                                  st_id, swl_list=swl_list, plots_dir=plots_dir, 
                                  split_seasons=split_seasons, kwargs=kwargs)
        fut_dict[st_id] = fut
    

    stid_to_label_to_year_to_extreme = {}
    # wait for all the plotting tasks to finish
    for st_id, fut in fut_dict.items():
        label_to_score, seasonal_scores, label_to_year_to_extreme = fut.result()

        if len(label_to_year_to_extreme) > 0:
            stid_to_label_to_year_to_extreme[st_id] = label_to_year_to_extreme

        if len(label_to_score) == 0:
            continue

        station_scores[st_id] = label_to_score
        for season, s_scores in seasonal_scores.items():
            if st_id in s_scores:
                season_to_station_to_scores[season][st_id] = s_scores[st_id]


    if "b2b_annual_extremes" in options:
        from surge_validation.extremes import annual_extreme_events
        annual_extreme_events.plot_all_stations_annual_extrema_scatter(stid_to_label_to_year_to_extreme, 
                                                                       label_to_color=data_colors, options=options,
                                                                       img_dir=plots_dir / "extremes")

    if annual_extreme_results is not None:
        annual_extreme_results.update(stid_to_label_to_year_to_extreme)

    return station_scores, season_to_station_to_scores


def compare_sims_timeseries_one_plot_per_fc(data_labels: list | tuple = (), 
                                            data_paths: dict = {}, 
                                            data_colors: dict = {},
                                            plots_dir: Path | None = None,
                                            station_dict=default_params.station_dict, st_time=None, en_time=None,
                                            linewidth=1, member_id="", options={}):
    """
    Use for comparing timeseries, more or less general interface
    :param data_labels:
    :param data_paths: Paths to the dat files prepared by loadprogs_python
    :param data_colors:
    :param plots_dir:
    :param station_dict:
    :param st_time:
    :param en_time:
    """

    assert data_labels is not None

    if not plots_dir is None:
        plots_dir.mkdir(parents=True, exist_ok=True)
    else:
        raise ValueError("The folder for output plots should be specified.")

    logging.info(f"reading data from {data_paths}")
    swl_list = [io_manager.read_wl_station_data(data_paths[label], station_dict=station_dict) for label in data_labels]
    model_labels = data_labels
    model_colors = [data_colors[label] for label in data_labels]

    for st_id in station_dict:
        plot_time_series_for_station_many_models_one_plot_per_fc(swl_list, st_id, st_time=st_time, en_time=en_time,
                                                                 img_dir=plots_dir, model_label_list=model_labels,
                                                                 model_colors=model_colors,
                                                                 linewidth=linewidth, station_dict=station_dict,
                                                                 member_id=member_id)


def main_compare_sims(station_dict=default_params.station_dict):
    # Plotting period
    st_time = datetime(2018, 6, 1)
    en_time = datetime(2018, 7, 1)

    detiding_plots_dir = Path(f"data/plots/detiding_comparisons/{st_time:%Y%m%d%H}_{en_time:%Y%m%d%H}_rdsps_par_vs_opr")
    if not detiding_plots_dir.is_dir():
        detiding_plots_dir.mkdir(parents=True, exist_ok=True)

    twl_obs_path = "/home/olh001/MATLAB/detide/data/obs_from_Natacha/Observations/tide_gauge/2018"
    twl = io_manager.read_wl_station_data(twl_obs_path, station_dict=station_dict)

    swl_paths = [
        "/home/olh001/MATLAB/detide/data/data_for_scoring_rdsps_parallel_2018042400_2018072000_datefix/surge_rdsps_parallel.dat",
        "/home/olh001/MATLAB/detide/data/data_for_scoring_rdsps_operational_2018042400_2018072000_datefix/surge_rdsps_operational.dat"
    ]

    swl_list = [io_manager.read_wl_station_data(swl_path, station_dict=station_dict) for swl_path in swl_paths]
    model_labels = ["RDSPS, parallel", "RDSPS, operational"]
    model_colors = ["r", "b"]

    for st_id in default_params.station_dict:
        plot_time_series_for_station_many_models(swl_list, st_id, st_time=st_time, en_time=en_time,
                                                 img_dir=detiding_plots_dir, model_label_list=model_labels,
                                                 model_colors=model_colors)


def main_compare_sims_levelling(station_dict=default_params.station_dict):
    # Plotting period
    st_time = datetime(2018, 8, 1, 0)
    en_time = datetime(2018, 10, 10, 0)

    detiding_plots_dir = Path(
        f"data/plots/detiding_comparisons/{st_time:%Y%m%d%H}_{en_time:%Y%m%d%H}_rdsps_lvl_vs_nolvl_{datetime.utcnow():%Y%m%d%H}")
    if not detiding_plots_dir.is_dir():
        detiding_plots_dir.mkdir(parents=True, exist_ok=True)

    twl_obs_path = "/home/olh001/MATLAB/detide/data/obs/merged_2017_201809"
    twl = io_manager.read_wl_station_data(twl_obs_path, station_dict=station_dict)

    swl_paths = [
        "/home/olh001/Python/loadprogs_python/data/data_for_scoring_rdsps_pseudo-analysis_lev_2018080100_2018100918_update/surge_rdsps_pseudo-analysis_lev.dat",
        "/home/olh001/Python/loadprogs_python/data/data_for_scoring_rdsps_pseudo-analysis_nolev_2018080100_2018100918_update/surge_rdsps_pseudo-analysis_nolev.dat"
    ]

    swl_list = [io_manager.read_wl_station_data(swl_path, station_dict=station_dict) for swl_path in swl_paths]
    model_labels = ["storm surge (levelled)", "unadjusted storm surge"]
    model_colors = ["r", "b"]

    for st_id in default_params.station_dict:
        plot_time_series_for_station_many_models(swl_list, st_id, st_time=st_time, en_time=en_time,
                                                 img_dir=detiding_plots_dir, model_label_list=model_labels,
                                                 model_colors=model_colors)


def main_compare_sims_levelling_long_period(station_dict=default_params.station_dict):
    # Plotting period
    st_time = datetime(2017, 1, 1, 0)
    en_time = datetime(2018, 10, 9, 18)

    detiding_plots_dir = Path(
        f"data/plots/detiding_comparisons/{st_time:%Y%m%d%H}_{en_time:%Y%m%d%H}_rdsps_lvl_vs_nolvl_{datetime.utcnow():%Y%m%d%H}_same_scale_001")
    if not detiding_plots_dir.is_dir():
        detiding_plots_dir.mkdir(parents=True, exist_ok=True)

    twl_obs_path = "/home/olh001/MATLAB/detide/data/obs/merged_2017_201809"
    twl = io_manager.read_wl_station_data(twl_obs_path, station_dict=station_dict)

    swl_paths = [
        "/home/olh001/Python/loadprogs_python/data/data_for_scoring_rdsps_pseudo-analysis_lev_2017010100_2018100918_update/surge_rdsps_pseudo-analysis_lev.dat",
        "/home/olh001/Python/loadprogs_python/data/data_for_scoring_rdsps_pseudo-analysis_nolev_2017010100_2018100918_update/surge_rdsps_pseudo-analysis_nolev.dat"
    ]

    swl_list = [io_manager.read_wl_station_data(swl_path, station_dict=station_dict) for swl_path in swl_paths]
    model_labels = ["storm surge (levelled)", "unadjusted storm surge"]
    model_colors = ["r", "b"]

    for st_id in default_params.station_dict:
        plot_time_series_for_station_many_models(swl_list, st_id, st_time=st_time, en_time=en_time,
                                                 img_dir=detiding_plots_dir, model_label_list=model_labels,
                                                 model_colors=model_colors)


def main_compare_sims_pn_vs_p0(station_dict=default_params.station_dict):
    # Plotting period
    st_time = datetime(2018, 4, 24, 0)
    en_time = datetime(2018, 10, 22, 12)

    detiding_plots_dir = Path(
        f"data/plots/detiding_comparisons/{st_time:%Y%m%d%H}_{en_time:%Y%m%d%H}_rdsps_PN_vs_P0_{datetime.utcnow():%Y%m%d%H}_ts_with_obs_001")
    if not detiding_plots_dir.is_dir():
        detiding_plots_dir.mkdir(parents=True, exist_ok=True)

    twl_obs_path = "/home/olh001/MATLAB/detide/data/obs/merged_2017_201810"
    twl = io_manager.read_wl_station_data(twl_obs_path, station_dict=station_dict)

    swl_paths = [
        "/home/olh001/Python/loadprogs_python/data/data_for_scoring_rdsps_forecast_PN_2018042400_2018102212/surge_rdsps_forecast_PN.dat",
        "/home/olh001/Python/loadprogs_python/data/data_for_scoring_rdsps_forecast_P0_2018042400_2018102212/surge_rdsps_forecast_P0.dat"
    ]

    swl_list = [io_manager.read_wl_station_data(swl_path, station_dict=station_dict) for swl_path in swl_paths]
    model_labels = ["storm surge (PN)", "storm surge (P0)"]
    model_colors = ["r", "b"]

    for st_id in default_params.station_dict:
        plot_time_series_for_station_many_models(swl_list, st_id, st_time=st_time, en_time=en_time,
                                                 img_dir=detiding_plots_dir, model_label_list=model_labels,
                                                 model_colors=model_colors, run_freq_hours=36)


if __name__ == '__main__':
    # main()
    # main_compare_sims_levelling_long_period()
    main_compare_sims_pn_vs_p0()
