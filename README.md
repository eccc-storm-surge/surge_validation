# Introduction

This project uses outputs from loadprogs_python to compute and plot scores. Can compare multiple model runs with observations at points (tide gauge locations).

# Usage

Configuration is done in python code. See examples in: `src/experiments/`. Just duplicate a script from `src/experiments/`, modify the copy to your needs and run the script.

Set `plot_best_model_maps` to `True` in an experiment's `options` to produce
overall best-model maps for gamma^2, sigma, and RMSE. Each PDF pairs a map
with the percentage and count of plotted stations won by each model in the pie
legend, avoiding overlapping labels for small slices. Only finite scores
are compared; exact ties form a separate category, and stations without
coordinates or any finite score for that metric are omitted.

On score maps relative to a reference, `ref = LABEL` identifies the reference
column; other columns show `Δ[LABEL - ref]`. Below each score's maps, a line
plot compares all models' differences from the reference at each station.
By default station indices follow south-to-north order. Set
`b2b_station_order_file` to a CSV with a `station_id` column to specify the
order; IDs must be nonempty and unique, and every plotted station must appear.
Extra stations are ignored. Each reference-map PDF has a corresponding `.stations.csv` file
mapping the zero-based indices to station IDs. Missing scores leave gaps in
the lines.
Score-map stations are drawn from south to north. `score_map_marker_size` is
a Matplotlib scatter area in points squared.

Annual extreme plots select the configured number of observed minima and maxima
per year, then match each to a model extreme within the configured event window.
They show, for each year, the sum of absolute model-observation differences.
Missing matches are omitted; a year with no matches is missing, not zero.
Consequently, annual sums may be based on different numbers of events.
The all-stations plots are grouped box plots, one box per model within each
year, in the same model order as the other plots; the legend shows the mean and
count of the available station-year sums.
With `b2b_annual_extremes` enabled, `annual_extremes_maps/` contains
reference-comparison maps and best-model maps with pie charts for each extreme
type. The reference is `b2b_ref_label`; without it, reference maps are skipped
with a warning. A station's score is the mean of its finite annual sums, and
the reference-map titles show equally weighted means across available stations.
Models may have different available years and numbers of matched events.
Missing scores are omitted, not treated as zero. Best-model maps compare
available finite scores and show exact ties separately.
Individual station extrema plots are disabled by default; set
`"plot_per_station": True` inside `b2b_annual_extremes` to enable them.

# Pixi

To load pixi on science use the following (or a more recent version):

```bash
. r.load.dot /fs/ssm/eccc/cmd/cmds/apps/pixi/202605/00/pixi_0.69.0_all
```

* Install dependencies (need to run only once on set up, after clone for example) 

  ```bash
  pixi install
  ```

* Run selected experiment:

  ```bash
  pixi run python -u src/surge_validation/experiments/nemo36_vs_40/ciopsw/ciopsw_twl_no_JdeF_SoG_rn_Dt.py
  ```
