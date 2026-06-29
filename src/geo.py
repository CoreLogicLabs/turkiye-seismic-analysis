"""Geospatial layer (Phase 4): GEM active faults + distance-to-nearest-fault.

Pipeline:
  1. ``fetch_faults`` downloads the GEM Global Active Faults harmonized GeoJSON
     (CC-BY-SA 4.0), clips it to the padded study bbox, and saves the subset to
     data/raw/ (git-ignored).
  2. ``enrich`` loads the cleaned catalog, reprojects both earthquakes and fault
     lines to a metric CRS (UTM 36N), computes each event's distance to the
     nearest mapped fault (km), and saves the enriched catalog to data/processed/.

Scientific framing: distance-to-fault describes the *spatial association* between
recorded events and *mapped* active faults. It is NOT a hazard model and NOT
prediction. GEM maps major active faults, not every structure, so a large
distance means "no nearby *mapped* fault," not "no fault."

TLS uses the OS trust store via ``truststore``; verification is never disabled.

Run from the project root:  ``python -m src.geo``
"""

import logging
import sys

try:
    import truststore

    truststore.inject_into_ssl()
    _TRUSTSTORE = True
except Exception:  # pragma: no cover
    _TRUSTSTORE = False

import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import box

from . import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("geo")


# --------------------------------------------------------------------------- #
# 1. Fault data                                                                 #
# --------------------------------------------------------------------------- #
def _padded_bbox_polygon():
    """Study bbox expanded by FAULT_CLIP_PAD_DEG on all sides (EPSG:4326)."""
    pad = config.FAULT_CLIP_PAD_DEG
    b = config.BBOX
    return box(
        b["minlongitude"] - pad,
        b["minlatitude"] - pad,
        b["maxlongitude"] + pad,
        b["maxlatitude"] + pad,
    )


def fetch_faults(force: bool = False) -> gpd.GeoDataFrame:
    """Download the GEM faults, clip to the padded bbox, and cache to data/raw/.

    The bytes are fetched with ``requests`` (OS trust store) and parsed locally,
    rather than letting GDAL fetch the URL, so the TLS path matches the rest of
    the project.
    """
    if config.FAULTS_GEOJSON.exists() and not force:
        logger.info("Using cached fault subset -> %s",
                    config.FAULTS_GEOJSON.relative_to(config.PROJECT_ROOT))
        return gpd.read_file(config.FAULTS_GEOJSON)

    logger.info("Downloading GEM Global Active Faults (TLS via %s) ...",
                "truststore" if _TRUSTSTORE else "requests default")
    resp = requests.get(config.GEM_FAULTS_URL,
                        headers={"User-Agent": config.USER_AGENT}, timeout=120)
    resp.raise_for_status()

    # Parse the global GeoJSON from the downloaded bytes.
    from io import BytesIO

    faults = gpd.read_file(BytesIO(resp.content))
    if faults.crs is None:
        faults = faults.set_crs(config.GEOGRAPHIC_CRS)
    logger.info("Global fault features: %d", len(faults))

    # Clip to the padded study area.
    clip_poly = _padded_bbox_polygon()
    region = gpd.GeoDataFrame(geometry=[clip_poly], crs=config.GEOGRAPHIC_CRS)
    faults_tr = gpd.clip(faults, region).reset_index(drop=True)
    faults_tr = faults_tr[~faults_tr.geometry.is_empty & faults_tr.geometry.notna()]
    logger.info("Fault features within padded Turkiye bbox: %d", len(faults_tr))

    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    faults_tr.to_file(config.FAULTS_GEOJSON, driver="GeoJSON")
    logger.info("Saved fault subset -> %s",
                config.FAULTS_GEOJSON.relative_to(config.PROJECT_ROOT))
    return faults_tr


def load_faults(metric: bool = False) -> gpd.GeoDataFrame:
    """Load the cached Türkiye fault subset (downloads it if missing)."""
    faults = fetch_faults()
    return faults.to_crs(config.METRIC_CRS) if metric else faults


# --------------------------------------------------------------------------- #
# 2. Distance-to-nearest-fault                                                  #
# --------------------------------------------------------------------------- #
def events_to_gdf(df: pd.DataFrame, metric: bool = False) -> gpd.GeoDataFrame:
    """Build a GeoDataFrame of earthquake epicentres from lon/lat columns."""
    gdf = gpd.GeoDataFrame(
        df.copy(),
        geometry=gpd.points_from_xy(df["longitude"], df["latitude"]),
        crs=config.GEOGRAPHIC_CRS,
    )
    return gdf.to_crs(config.METRIC_CRS) if metric else gdf


def compute_distance_to_fault(df: pd.DataFrame) -> pd.Series:
    """Return distance (km) from each event to the nearest mapped fault.

    Both layers are reprojected to the metric CRS first, so distances are true
    ground distances in kilometres (never degrees). Uses a nearest spatial join.
    """
    events_m = events_to_gdf(df, metric=True)
    faults_m = load_faults(metric=True)[["geometry"]].reset_index(drop=True)

    joined = gpd.sjoin_nearest(
        events_m[["geometry"]], faults_m, how="left", distance_col="dist_m"
    )
    # sjoin_nearest can emit >1 row per event on exact ties; keep the first.
    joined = joined[~joined.index.duplicated(keep="first")]
    dist_km = (joined["dist_m"] / 1000.0).reindex(df.index)
    return dist_km.rename("distance_to_fault_km")


def enrich(save: bool = True) -> pd.DataFrame:
    """Add ``distance_to_fault_km`` to the cleaned catalog and save it."""
    if config.PROCESSED_PARQUET.exists():
        df = pd.read_parquet(config.PROCESSED_PARQUET)
    else:
        df = pd.read_csv(config.PROCESSED_CSV, encoding="utf-8", parse_dates=["time"])
    logger.info("Loaded cleaned catalog: %d events", len(df))

    df = df.reset_index(drop=True)
    df["distance_to_fault_km"] = compute_distance_to_fault(df).round(3)

    d = df["distance_to_fault_km"]
    logger.info("distance_to_fault_km -> min %.2f, median %.2f, mean %.2f, max %.2f km",
                d.min(), d.median(), d.mean(), d.max())
    logger.info("within 5 km of a mapped fault: %.1f%%", 100 * (d <= 5).mean())

    if save:
        config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        df.to_csv(config.ENRICHED_CSV, index=False, encoding="utf-8")
        df.to_parquet(config.ENRICHED_PARQUET, index=False)
        logger.info("Saved enriched catalog -> %s (+ .parquet)",
                    config.ENRICHED_CSV.relative_to(config.PROJECT_ROOT))
    return df


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    fetch_faults()
    enrich(save=True)


if __name__ == "__main__":
    main()
