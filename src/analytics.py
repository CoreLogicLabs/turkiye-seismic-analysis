"""Single source of truth (SSOT) for every metric used in the EDA notebook.

The notebook imports these functions and never recomputes aggregates ad hoc.
All functions take the cleaned DataFrame (see ``clean.py``) and return plain
pandas / numpy objects ready for tabulation or plotting.

Scientific framing: these are DESCRIPTIVE summaries of the recorded catalog.
Nothing here forecasts future earthquakes.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


# --------------------------------------------------------------------------- #
# Loading                                                                       #
# --------------------------------------------------------------------------- #
def load_clean(path=None) -> pd.DataFrame:
    """Load the cleaned catalog. Prefers Parquet (typed), falls back to CSV."""
    if path is not None:
        return pd.read_parquet(path) if str(path).endswith(".parquet") else pd.read_csv(path)
    if config.PROCESSED_PARQUET.exists():
        return pd.read_parquet(config.PROCESSED_PARQUET)
    df = pd.read_csv(config.PROCESSED_CSV, encoding="utf-8", parse_dates=["time"])
    return df


def load_enriched(path=None) -> pd.DataFrame:
    """Load the fault-distance-enriched catalog, falling back to the clean one.

    Use this in the notebook/dashboard so ``distance_to_fault_km`` is available;
    every other column is identical to the cleaned catalog.
    """
    if path is not None:
        return pd.read_parquet(path) if str(path).endswith(".parquet") else pd.read_csv(path)
    if config.ENRICHED_PARQUET.exists():
        return pd.read_parquet(config.ENRICHED_PARQUET)
    if config.ENRICHED_CSV.exists():
        return pd.read_csv(config.ENRICHED_CSV, encoding="utf-8", parse_dates=["time"])
    return load_clean()


def has_fault_distance(df: pd.DataFrame) -> bool:
    """True if the fault-distance enrichment column is present."""
    return "distance_to_fault_km" in df.columns


# --------------------------------------------------------------------------- #
# Overview                                                                      #
# --------------------------------------------------------------------------- #
def overview(df: pd.DataFrame) -> dict:
    """Headline catalog facts: count, span, completeness, strongest event."""
    strongest = df.loc[df["mag"].idxmax()]
    missing = {c: int(df[c].isna().sum()) for c in config.REQUIRED_FIELDS if c in df}
    return {
        "n_events": int(len(df)),
        "date_min": df["time"].min(),
        "date_max": df["time"].max(),
        "mag_min": float(df["mag"].min()),
        "mag_median": float(df["mag"].median()),
        "mag_max": float(df["mag"].max()),
        "missing_required": missing,
        "strongest_mag": float(strongest["mag"]),
        "strongest_place": str(strongest["place"]),
        "strongest_time": strongest["time"],
        "n_status_reviewed": int((df.get("status") == "reviewed").sum()),
    }


# --------------------------------------------------------------------------- #
# Section 1 — Magnitude distribution & Gutenberg-Richter                        #
# --------------------------------------------------------------------------- #
def magnitude_bin_counts(df: pd.DataFrame) -> pd.Series:
    """Event counts per configured magnitude bin (3.0-3.9 ... 6.0+)."""
    return (
        df["mag_bin"].value_counts()
        .reindex(config.MAG_BIN_LABELS, fill_value=0)
        .rename("count")
    )


def magnitude_histogram(df: pd.DataFrame, bin_width: float = 0.1):
    """Return (bin_edges, counts, centers) for a fine magnitude histogram."""
    lo = np.floor(df["mag"].min() * 10) / 10
    hi = np.ceil(df["mag"].max() * 10) / 10
    edges = np.arange(lo, hi + bin_width, bin_width)
    counts, edges = np.histogram(df["mag"].dropna(), bins=edges)
    centers = (edges[:-1] + edges[1:]) / 2
    return edges, counts, centers


def gutenberg_richter(df: pd.DataFrame, step: float = 0.1) -> pd.DataFrame:
    """Cumulative frequency-magnitude distribution.

    Returns one row per magnitude threshold with the cumulative number of
    events at or above that threshold (N) and its base-10 logarithm. The
    Gutenberg-Richter law states log10(N) is roughly linear in magnitude.
    """
    mags = df["mag"].dropna().to_numpy()
    lo = np.floor(mags.min() * 10) / 10
    hi = np.floor(mags.max() * 10) / 10
    thresholds = np.round(np.arange(lo, hi + step, step), 2)
    n_at_least = np.array([(mags >= t).sum() for t in thresholds], dtype=float)
    with np.errstate(divide="ignore"):
        log_n = np.where(n_at_least > 0, np.log10(n_at_least), np.nan)
    return pd.DataFrame(
        {"magnitude": thresholds, "n_at_least": n_at_least.astype(int), "log10_n": log_n}
    )


def estimate_b_value(df: pd.DataFrame, bin_width: float = 0.1) -> dict:
    """Descriptive Gutenberg-Richter b-value via the Aki (1965) MLE.

    Magnitude of completeness (Mc) is taken as the peak of the incremental
    magnitude histogram (the maximum-curvature heuristic). The b-value is then
    b = log10(e) / (mean(M | M>=Mc) - (Mc - bin_width/2)). A least-squares slope
    over the complete range is returned too, for drawing a reference line.

    This is a descriptive catalog statistic, NOT a hazard estimate.
    """
    mags = df["mag"].dropna().to_numpy()
    edges, counts, centers = magnitude_histogram(df, bin_width)
    mc = float(np.round(centers[int(np.argmax(counts))], 1))

    above = mags[mags >= mc - 1e-9]
    mean_above = above.mean()
    b_mle = np.log10(np.e) / (mean_above - (mc - bin_width / 2.0))
    a_value = np.log10(len(above)) + b_mle * mc

    # Least-squares slope of log10(cumulative) over [Mc, Mc+2] for a fit line.
    gr = gutenberg_richter(df, step=bin_width)
    fit_mask = (gr["magnitude"] >= mc) & (gr["magnitude"] <= mc + 2.0) & (gr["n_at_least"] > 0)
    fm = gr.loc[fit_mask, "magnitude"].to_numpy()
    fy = gr.loc[fit_mask, "log10_n"].to_numpy()
    ls_slope, ls_intercept = np.polyfit(fm, fy, 1)

    return {
        "mc": mc,
        "b_mle": float(b_mle),
        "a_value": float(a_value),
        "n_above_mc": int(len(above)),
        "ls_slope": float(ls_slope),
        "ls_intercept": float(ls_intercept),
        "fit_mag_range": (float(fm.min()), float(fm.max())),
    }


# --------------------------------------------------------------------------- #
# Section 2 — Depth distribution                                                #
# --------------------------------------------------------------------------- #
def depth_band_counts(df: pd.DataFrame) -> pd.Series:
    """Event counts per standard seismological depth band."""
    return (
        df["depth_band"].value_counts()
        .reindex(config.DEPTH_BIN_LABELS, fill_value=0)
        .rename("count")
    )


def depth_histogram(df: pd.DataFrame, bin_width: float = 2.0, max_depth: float = 100.0):
    """Return (edges, counts, centers) for a depth histogram up to max_depth km.

    Events deeper than max_depth are summed into the final bin so the tail is
    represented rather than dropped; ``n_beyond`` is reported separately.
    """
    d = df["depth"].dropna().to_numpy()
    edges = np.arange(0.0, max_depth + bin_width, bin_width)
    clipped = np.clip(d, edges[0], edges[-1] - 1e-9)
    counts, edges = np.histogram(clipped, bins=edges)
    centers = (edges[:-1] + edges[1:]) / 2
    n_beyond = int((d > max_depth).sum())
    return edges, counts, centers, n_beyond


def fixed_depth_share(df: pd.DataFrame, value: float = 10.0) -> float:
    """Percent of events whose depth equals a fixed value (USGS uses 10 km when
    depth is unconstrained) — a depth-precision caveat, returned descriptively."""
    return float(100 * (df["depth"] == value).mean())


def depth_stats(df: pd.DataFrame) -> dict:
    """Summary statistics for hypocentral depth (km)."""
    d = df["depth"].dropna()
    bands = depth_band_counts(df)
    return {
        "min": float(d.min()),
        "median": float(d.median()),
        "mean": float(d.mean()),
        "max": float(d.max()),
        "p95": float(d.quantile(0.95)),
        "pct_shallow": float(100 * bands.iloc[0] / bands.sum()),
    }


# --------------------------------------------------------------------------- #
# Section 3 — Geographic distribution                                           #
# --------------------------------------------------------------------------- #
def geo_points(df: pd.DataFrame, min_mag: float | None = None) -> pd.DataFrame:
    """Longitude/latitude/magnitude/depth points for mapping (optionally M>=)."""
    sub = df if min_mag is None else df[df["mag"] >= min_mag]
    return sub[["longitude", "latitude", "mag", "depth", "place"]].dropna(
        subset=["longitude", "latitude"]
    ).copy()


def place_encoding_issue(df: pd.DataFrame) -> dict:
    """Quantify a USGS *source* data quirk: many place strings have Turkish-only
    characters (ı, İ, ş, ğ) lossily replaced with a literal '?'.

    This is upstream in the USGS catalog (preserved verbatim by our pipeline), it
    affects only the cosmetic ``place`` label, and it does NOT touch coordinates,
    depth or magnitude. Reported descriptively so the notebook can disclose it.
    """
    has_q = df["place"].astype("string").str.contains("?", regex=False, na=False)
    n = int(has_q.sum())
    return {"n_affected": n, "pct_affected": float(100 * n / len(df))}


def country_split(df: pd.DataFrame, top: int = 8) -> pd.Series:
    """Rough country attribution from the trailing token of the place string.

    USGS place strings end in a country/region name ("... , Turkey"). This is a
    coarse split only — it documents that a rectangular bbox catches some events
    just over the border; it is not authoritative geocoding.
    """
    country = (
        df["place"].astype("string").str.rsplit(",", n=1).str[-1].str.strip()
    )
    return country.value_counts().head(top).rename("count")


# --------------------------------------------------------------------------- #
# Section 4 — Activity over time (trend-safe at M>=4)                            #
# --------------------------------------------------------------------------- #
def events_per_year(df: pd.DataFrame, min_mag: float | None = None) -> pd.Series:
    """Events per calendar year, reindexed to a gap-free year range."""
    sub = df if min_mag is None else df[df["mag"] >= min_mag]
    counts = sub.groupby(sub["time"].dt.year).size()
    full = range(int(df["time"].dt.year.min()), int(df["time"].dt.year.max()) + 1)
    return counts.reindex(full, fill_value=0).rename("count")


def events_per_decade(df: pd.DataFrame, min_mag: float | None = None) -> pd.Series:
    """Events per decade (optionally restricted to M>=min_mag)."""
    sub = df if min_mag is None else df[df["mag"] >= min_mag]
    decade = (sub["time"].dt.year // 10 * 10)
    return sub.groupby(decade).size().rename("count")


def decade_completeness_table(df: pd.DataFrame) -> pd.DataFrame:
    """Side-by-side events per decade at M>=3 vs M>=4.

    This is the methodological centerpiece: the M>=3 column carries the
    1990s/2000s completeness bulge (a catalog artifact); the M>=4 column does
    not, which is why time trends use M>=4.
    """
    all3 = events_per_decade(df, min_mag=config.MIN_MAGNITUDE)
    m4 = events_per_decade(df, min_mag=config.MIN_MAG_FOR_TRENDS)
    out = pd.DataFrame({"M>=3.0": all3, "M>=4.0": m4}).fillna(0).astype(int)
    out.index = [f"{int(d)}s" for d in out.index]
    out.index.name = "decade"
    return out


# --------------------------------------------------------------------------- #
# Section 5 — Notable events & magnitude over time                              #
# --------------------------------------------------------------------------- #
def largest_events(df: pd.DataFrame, min_mag: float = 6.0) -> pd.DataFrame:
    """Strongest events (default M>=6), newest impact first, for a table."""
    cols = ["time", "mag", "magType", "depth", "latitude", "longitude", "place"]
    out = df[df["mag"] >= min_mag][cols].sort_values("mag", ascending=False)
    return out.reset_index(drop=True)


def magnitude_time_points(df: pd.DataFrame, min_mag: float = 4.0) -> pd.DataFrame:
    """Time/magnitude points for the magnitude-over-time scatter (M>=min_mag)."""
    return df[df["mag"] >= min_mag][["time", "mag", "magType", "place"]].copy()


# --------------------------------------------------------------------------- #
# Section 7 — Distance to nearest mapped active fault (Phase 4)                  #
# --------------------------------------------------------------------------- #
def distance_stats(df: pd.DataFrame) -> dict:
    """Summary of distance-to-nearest-mapped-fault (km), incl. within-X-km shares."""
    d = df["distance_to_fault_km"].dropna()
    out = {
        "n": int(len(d)),
        "min": float(d.min()),
        "median": float(d.median()),
        "mean": float(d.mean()),
        "p90": float(d.quantile(0.90)),
        "max": float(d.max()),
    }
    for t in config.DISTANCE_THRESHOLDS_KM:
        out[f"pct_within_{t:g}km"] = float(100 * (d <= t).mean())
    return out


def distance_histogram(df: pd.DataFrame, bin_width: float = 2.0, max_km: float = 60.0):
    """Return (edges, counts, centers, n_beyond) for a distance histogram.

    Events farther than ``max_km`` are folded into the final bin so the long
    right tail is represented; ``n_beyond`` reports how many.
    """
    d = df["distance_to_fault_km"].dropna().to_numpy()
    edges = np.arange(0.0, max_km + bin_width, bin_width)
    clipped = np.clip(d, edges[0], edges[-1] - 1e-9)
    counts, edges = np.histogram(clipped, bins=edges)
    centers = (edges[:-1] + edges[1:]) / 2
    n_beyond = int((d > max_km).sum())
    return edges, counts, centers, n_beyond


def distance_by_magbin(df: pd.DataFrame) -> pd.DataFrame:
    """Median/mean distance-to-fault and within-5km share, per magnitude bin.

    Addresses the descriptive question: do larger events sit nearer *mapped*
    faults? Returned as a table; interpretation is left tempered (mapping
    completeness varies, small-N at high magnitude).
    """
    g = df.dropna(subset=["distance_to_fault_km"]).groupby("mag_bin", observed=True)
    out = g["distance_to_fault_km"].agg(
        n="count", median="median", mean="mean"
    )
    out["pct_within_5km"] = g["distance_to_fault_km"].apply(lambda s: 100 * (s <= 5).mean())
    return out.reindex(config.MAG_BIN_LABELS).dropna(how="all")


def fault_lines_lonlat(faults_gdf):
    """Yield (lon_list, lat_list) per fault geometry for plotting basemap-free.

    Accepts a GeoDataFrame in EPSG:4326 (Line/MultiLine). Kept here so the
    notebook and dashboard share one fault-rendering helper.
    """
    segments = []
    for geom in faults_gdf.geometry:
        if geom is None or geom.is_empty:
            continue
        parts = geom.geoms if geom.geom_type.startswith("Multi") else [geom]
        for part in parts:
            xs, ys = part.xy
            segments.append((list(xs), list(ys)))
    return segments
