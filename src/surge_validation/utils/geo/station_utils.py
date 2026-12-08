
from pathlib import Path
import pandas as pd
import geopandas as gpd
from surge_validation import io_manager
from cartopy import crs as ccrs
from cartopy import feature as cfeature
from cartopy.io import shapereader
from cartopy.mpl.geoaxes import GeoAxes
import matplotlib.pyplot as plt
from shapely.geometry import GeometryCollection, LineString, MultiPolygon, Polygon
from shapely.ops import nearest_points, unary_union

plt.rcParams["font.size"] = 16
plt.rcParams["font.weight"] = "bold"


def _land_component_coastlines(geometry):
    if isinstance(geometry, Polygon):
        return [LineString(geometry.exterior.coords)]
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        return [
            coastline
            for component in geometry.geoms
            for coastline in _land_component_coastlines(component)
        ]
    if not geometry.is_empty:
        raise TypeError(f"Unsupported land geometry: {geometry.geom_type}")
    return []


def order_stations_along_coastlines(station_id_to_coords):
    """Return separate station paths along the dissolved coast of each continent."""
    df = pd.DataFrame(
        [
            {"station_id": station_id, "lons": coords[0], "lats": coords[1]}
            for station_id, coords in station_id_to_coords.items()
        ]
    )
    if df.empty:
        return [], df

    gdf = gpd.GeoDataFrame(
        df,
        geometry=gpd.points_from_xy(df["lons"], df["lats"]),
        crs="EPSG:4326"
    )

    country_geometries_by_continent = {}
    country_reader = shapereader.Reader(
        shapereader.natural_earth(
            resolution="50m",
            category="cultural",
            name="admin_0_countries",
        )
    )
    for country in country_reader.records():
        continent = country.attributes["CONTINENT"]
        country_geometries_by_continent.setdefault(continent, []).append(country.geometry)

    coastline_lines = []
    for continent in sorted(country_geometries_by_continent):
        dissolved_land = unary_union(country_geometries_by_continent[continent])
        coastline_lines.extend(_land_component_coastlines(dissolved_land))

    coast_gpd = gpd.GeoDataFrame(
        {"coastline_id": range(len(coastline_lines))},
        geometry=coastline_lines,
        crs="EPSG:4326"
    )
    if coast_gpd.empty:
        raise ValueError("Natural Earth did not provide any coastline lines.")

    metric_crs = "EPSG:4087"
    gdf = gdf.to_crs(metric_crs)
    coast_gpd = coast_gpd.to_crs(metric_crs)

    joined_df = gpd.sjoin_nearest(gdf, coast_gpd, distance_col="distance_to_coast")
    # A station can tie between coastline pieces; keep its closest match only.
    joined_df = (
        joined_df.sort_values(
            ["distance_to_coast", "coastline_id"], kind="stable"
        )
        .loc[lambda rows: ~rows.index.duplicated(keep="first")]
    )

    coastline_positions = []
    for _, row in joined_df.iterrows():
        station_point = row["geometry"]
        nearest_coast_segment = coast_gpd.loc[row["coastline_id"], "geometry"]
        nearest_geom_point = nearest_points(nearest_coast_segment, station_point)[0]
        coastline_positions.append(nearest_coast_segment.project(nearest_geom_point))

    joined_df["coastline_position"] = coastline_positions
    station_paths = [
        group.sort_values("coastline_position", kind="stable").index
        for _, group in joined_df.groupby("coastline_id", sort=True)
    ]

    return station_paths, df


def main():

    obs_file = Path("/home/olh001/Python/surgemip/data/obs/gesla3_surgemip.obs")

    station_dict = io_manager.read_station_coords_dict_from_obs(obs_file)

    station_dict = {k: v for k, v in list(station_dict.items())}

    for i, (sid, coords) in enumerate(station_dict.items()):
        print(f"{sid=}; {coords=}")
        if i > 5:
            break

    station_paths, df = order_stations_along_coastlines(station_dict)

    # lons, lats = list(zip(*[pair for k, pair in ordered.items()]))

    fig = plt.figure(figsize=(20, 10))
    prj = ccrs.PlateCarree(central_longitude=0)
    data_prj = ccrs.Geodetic()
    ax: GeoAxes = fig.add_subplot(projection=prj)


    ordered_indices = [index for path in station_paths for index in path]
    for path in station_paths:
        ax.plot(
            df.loc[path, "lons"],
            df.loc[path, "lats"],
            transform=data_prj,
            color="b",
        )
    sc = ax.scatter(
        df.loc[ordered_indices, "lons"],
        df.loc[ordered_indices, "lats"],
        c=range(len(ordered_indices)),
        cmap="plasma",
        s=100,
        transform=data_prj,
    )

    ax.coastlines(resolution="110m")
    ax.gridlines()
    plt.colorbar(
        sc,
        label="Station index (start from 0)",
        orientation="horizontal",
        pad=0.05,
    )

    fig.savefig("test-surgemip-station-order.png")

if __name__ == "__main__":
    main()
