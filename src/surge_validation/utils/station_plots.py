from pathlib import Path


def should_plot_station(path: Path, options: dict | None = None) -> bool:
    """Keep nonempty station plots unless regeneration is requested."""
    return (options or {}).get("overwrite_station_plots", False) or not (
        path.is_file() and path.stat().st_size > 0
    )
