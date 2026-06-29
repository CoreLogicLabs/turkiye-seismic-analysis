"""Central configuration for the Türkiye seismic-activity EDA pipeline.

All constants live here: the study area, time window, magnitude scope, USGS
endpoint, output paths, the fields we keep, and the documented data-quality
caveats. Paths are resolved relative to the project root so the pipeline is
reproducible on any machine (no hard-coded personal absolute paths).

Scientific framing: this project is a DESCRIPTIVE / EXPLORATORY analysis of
recorded seismicity. It is NOT earthquake prediction. See README.md.
"""

from pathlib import Path

# --------------------------------------------------------------------------- #
# Paths (relative to the project root, which is the parent of this src/ dir)   #
# --------------------------------------------------------------------------- #
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"

# Canonical output filenames
RAW_CSV = RAW_DIR / "usgs_turkiye_earthquakes_raw.csv"
PROCESSED_CSV = PROCESSED_DIR / "turkiye_earthquakes_clean.csv"
PROCESSED_PARQUET = PROCESSED_DIR / "turkiye_earthquakes_clean.parquet"

# Geospatial layer (Phase 4): GEM active faults + distance-enriched catalog
FAULTS_GEOJSON = RAW_DIR / "gem_faults_turkiye.geojson"        # clipped to padded bbox
ENRICHED_CSV = PROCESSED_DIR / "turkiye_earthquakes_enriched.csv"
ENRICHED_PARQUET = PROCESSED_DIR / "turkiye_earthquakes_enriched.parquet"

# --------------------------------------------------------------------------- #
# Data source: USGS FDSN Event API (public domain, no API key required)        #
# --------------------------------------------------------------------------- #
USGS_QUERY_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
USGS_COUNT_URL = "https://earthquake.usgs.gov/fdsnws/event/1/count"

# Identify ourselves politely to the API.
USER_AGENT = "turkiye-seismic-analysis/0.1 (educational EDA; +https://github.com)"

# A single FDSN query is capped at this many events server-side. Below this we
# can pull in one request; above it we would have to page by time window.
USGS_MAX_QUERY = 20_000

# --------------------------------------------------------------------------- #
# Study scope (decisions locked during the discovery phase)                    #
# --------------------------------------------------------------------------- #
# Türkiye bounding box (decimal degrees).
BBOX = {
    "minlatitude": 35.8,
    "maxlatitude": 42.1,
    "minlongitude": 25.9,
    "maxlongitude": 44.8,
}

# Time window: the instrumental era with reasonably consistent coverage.
START_DATE = "1970-01-01"
END_DATE = "2025-12-31"

# Magnitude floor for the pulled catalog (~13k events at M>=3, a single query).
MIN_MAGNITUDE = 3.0

# --------------------------------------------------------------------------- #
# Geospatial settings (Phase 4)                                                 #
# --------------------------------------------------------------------------- #
# GEM Global Active Faults Database (CC-BY-SA 4.0), harmonized GeoJSON in
# EPSG:4326. We download the global file and clip it to the padded study bbox.
GEM_FAULTS_URL = (
    "https://raw.githubusercontent.com/GEMScienceTools/gem-global-active-faults/"
    "master/geojson/gem_active_faults_harmonized.geojson"
)

# Metric CRS for distance math: UTM zone 36N (central meridian 33E) covers
# Türkiye. Distance-to-NEAREST-fault is a local measurement (event and nearest
# fault segment are close together), so UTM zone-edge scale distortion (<~1% at
# the far west/east) inflates a local distance by well under a kilometre, which
# is negligible for this descriptive analysis.
METRIC_CRS = "EPSG:32636"
GEOGRAPHIC_CRS = "EPSG:4326"

# Pad the fault clip beyond the earthquake bbox so that an event near the bbox
# edge can still find its true nearest fault just outside the box (in degrees).
FAULT_CLIP_PAD_DEG = 1.0

# "Within X km of a mapped fault" thresholds reported in the distance summary.
DISTANCE_THRESHOLDS_KM = [2.0, 5.0, 10.0, 25.0, 50.0]

# --------------------------------------------------------------------------- #
# Fields                                                                        #
# --------------------------------------------------------------------------- #
# Core fields kept for the analysis.
CORE_FIELDS = [
    "time",       # origin time (UTC, ISO 8601 in the raw CSV)
    "latitude",   # decimal degrees
    "longitude",  # decimal degrees
    "depth",      # km below surface
    "mag",        # magnitude value
    "magType",    # magnitude type (mb, mwr, mww, ml, ...)
    "place",      # human-readable location string (may contain Turkish chars)
    "id",         # unique USGS event id (for de-duplication / provenance)
    "net",        # contributing network
    "status",     # "reviewed" vs "automatic"
]

# Extra columns retained for an optional data-quality discussion later.
QUALITY_FIELDS = [
    "horizontalError",  # location horizontal error (km)
    "depthError",       # depth error (km)
    "magError",         # magnitude error
]

KEEP_FIELDS = CORE_FIELDS + QUALITY_FIELDS

# Numeric columns (cast during cleaning).
NUMERIC_FIELDS = [
    "latitude", "longitude", "depth", "mag",
    "horizontalError", "depthError", "magError",
]

# Fields that must never be missing in a usable record.
REQUIRED_FIELDS = ["time", "latitude", "longitude", "depth", "mag", "place"]

# --------------------------------------------------------------------------- #
# Derived-field definitions                                                     #
# --------------------------------------------------------------------------- #
# Magnitude bins. Edges are right-open: [3,4) -> "3.0-3.9", etc.
MAG_BIN_EDGES = [3.0, 4.0, 5.0, 6.0, float("inf")]
MAG_BIN_LABELS = ["3.0-3.9", "4.0-4.9", "5.0-5.9", "6.0+"]

# Depth bins follow standard seismology bands (km). Right-open intervals:
#   shallow      : depth < 70
#   intermediate : 70 <= depth < 300
#   deep         : depth >= 300
DEPTH_BIN_EDGES = [float("-inf"), 70.0, 300.0, float("inf")]
DEPTH_BIN_LABELS = ["shallow (<70 km)", "intermediate (70-300 km)", "deep (>300 km)"]

# --------------------------------------------------------------------------- #
# Documented data-quality caveats (surfaced by the notebook in the next phase) #
# --------------------------------------------------------------------------- #
# Below this magnitude the USGS catalog's completeness for Türkiye varies over
# time (a 1990s/2000s ingestion bulge), so trend-over-time charts should be
# restricted to M >= this value to avoid mistaking a catalog artifact for a
# real change in seismicity.
MIN_MAG_FOR_TRENDS = 4.0

COMPLETENESS_CAVEAT = (
    "Catalog completeness for small events (M<4) is NOT uniform over time in the "
    "USGS catalog for Türkiye: events-per-decade at M>=3 show a large 1990s/2000s "
    "bulge that reflects which contributing catalogs USGS ingested, not a real "
    "change in seismicity. Restrict any time-trend analysis to M>={:.1f}.".format(
        MIN_MAG_FOR_TRENDS
    )
)

MAGTYPE_CAVEAT = (
    "Magnitudes are reported in mixed types. In this M>=3 catalog the most common "
    "are duration 'md' and body-wave 'mb', with local 'ml' and moment-magnitude "
    "variants (mw/mwr/mww/mwc) for larger events. These types are computed "
    "differently and some (notably 'mb') saturate at high magnitude, so magnitude "
    "values are not perfectly homogeneous across the catalog. Treat cross-type "
    "magnitude comparisons with care."
)
