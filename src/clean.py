"""Clean the raw USGS catalog and add EDA-ready derived fields.

Reads ``data/raw/`` CSV, parses/casts types, keeps the configured fields, adds
derived columns (year, decade, magnitude bin, depth band), runs a missing-value
check on required fields, and writes both CSV and Parquet to ``data/processed/``.

Nothing is dropped for being "inconvenient": data-quality issues are documented
(see config.COMPLETENESS_CAVEAT / config.MAGTYPE_CAVEAT) and surfaced in the
summary, not silently removed. Only genuinely unusable rows (missing required
fields) would be reported.

Run from the project root:  ``python -m src.clean``
"""

import logging
import sys

import numpy as np
import pandas as pd

from . import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("clean")


def load_raw(path=None) -> pd.DataFrame:
    """Load the raw USGS CSV (UTF-8), keeping only configured columns."""
    path = path or config.RAW_CSV
    # Read everything as-is first; USGS CSV is UTF-8.
    df = pd.read_csv(path, encoding="utf-8")
    present = [c for c in config.KEEP_FIELDS if c in df.columns]
    missing_cols = [c for c in config.KEEP_FIELDS if c not in df.columns]
    if missing_cols:
        logger.warning("Configured columns absent from raw CSV: %s", missing_cols)
    return df[present].copy()


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Parse types and add derived fields. Returns the cleaned frame."""
    df = df.copy()

    # --- Time -> tz-aware UTC datetime. Parsing is format-driven (ISO 8601),
    # so the system locale never injects localized month names. ---
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")

    # --- Numeric casts ---
    for col in config.NUMERIC_FIELDS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # --- String/categorical tidy ---
    for col in ["magType", "place", "id", "net", "status"]:
        if col in df.columns:
            df[col] = df[col].astype("string").str.strip()

    # Sort chronologically and de-duplicate on the unique event id.
    df = df.sort_values("time").reset_index(drop=True)
    before = len(df)
    if "id" in df.columns:
        df = df.drop_duplicates(subset="id").reset_index(drop=True)
    n_dupes = before - len(df)
    if n_dupes:
        logger.info("Dropped %d duplicate event id(s).", n_dupes)

    # --- Derived: year, decade ---
    df["year"] = df["time"].dt.year.astype("Int64")
    df["decade"] = (df["year"] // 10 * 10).astype("Int64")

    # --- Derived: magnitude bin (right-open intervals) ---
    df["mag_bin"] = pd.cut(
        df["mag"],
        bins=config.MAG_BIN_EDGES,
        labels=config.MAG_BIN_LABELS,
        right=False,
    )

    # --- Derived: depth band (standard seismology bands, right-open) ---
    df["depth_band"] = pd.cut(
        df["depth"],
        bins=config.DEPTH_BIN_EDGES,
        labels=config.DEPTH_BIN_LABELS,
        right=False,
    )

    return df


def check_missing(df: pd.DataFrame) -> pd.Series:
    """Return per-column missing counts for required fields."""
    cols = [c for c in config.REQUIRED_FIELDS if c in df.columns]
    return df[cols].isna().sum()


def save(df: pd.DataFrame) -> None:
    """Write cleaned data as both CSV and Parquet to data/processed/."""
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(config.PROCESSED_CSV, index=False, encoding="utf-8")
    df.to_parquet(config.PROCESSED_PARQUET, index=False)
    logger.info(
        "Saved cleaned data -> %s (+ .parquet)",
        config.PROCESSED_CSV.relative_to(config.PROJECT_ROOT),
    )


def summarize(df: pd.DataFrame) -> None:
    """Print a human-readable cleaning summary (ASCII-only for console safety)."""
    line = "-" * 64
    print("\n" + line)
    print(f"CLEANING SUMMARY -- Turkiye earthquakes (USGS FDSN, M>={config.MIN_MAGNITUDE:.1f})")
    print(line)

    # Record count
    print(f"Records: {len(df):,}")

    # Date range (formatted with fixed tokens, English/ASCII)
    tmin = df["time"].min()
    tmax = df["time"].max()
    print(f"Date range (UTC): {tmin:%Y-%m-%d} .. {tmax:%Y-%m-%d}")

    # Magnitude distribution by bin
    print("\nMagnitude distribution (by bin):")
    mag_counts = df["mag_bin"].value_counts().reindex(config.MAG_BIN_LABELS, fill_value=0)
    for label, n in mag_counts.items():
        print(f"  {label:<8} : {n:>7,}")
    print(f"  mag min/median/max: "
          f"{df['mag'].min():.1f} / {df['mag'].median():.1f} / {df['mag'].max():.1f}")

    # Depth bands
    print("\nDepth bands:")
    depth_counts = df["depth_band"].value_counts().reindex(
        config.DEPTH_BIN_LABELS, fill_value=0
    )
    for label, n in depth_counts.items():
        print(f"  {label:<26} : {n:>7,}")

    # magType breakdown
    print("\nMagnitude-type (magType) breakdown:")
    for mt, n in df["magType"].value_counts(dropna=False).items():
        print(f"  {str(mt):<8} : {n:>7,}")

    # Events per decade -- the catalog-completeness bulge should be visible here.
    print("\nEvents per decade (watch the 1990s/2000s completeness bulge):")
    per_decade = df.groupby("decade", dropna=True).size()
    for decade, n in per_decade.items():
        bar = "#" * int(n / max(per_decade.max(), 1) * 40)
        print(f"  {int(decade)}s : {n:>6,}  {bar}")

    # For contrast: the same table restricted to M>=trend-floor (artifact-free).
    floor = config.MIN_MAG_FOR_TRENDS
    print(f"\nEvents per decade at M>={floor:.1f} (recommended for time trends):")
    per_decade_trend = (
        df[df["mag"] >= floor].groupby("decade", dropna=True).size()
    )
    for decade, n in per_decade_trend.items():
        print(f"  {int(decade)}s : {n:>6,}")

    # Missing-value check on required fields
    print("\nMissing-value check (required fields):")
    miss = check_missing(df)
    any_missing = False
    for col, n in miss.items():
        flag = "" if n == 0 else "  <-- ATTENTION"
        if n:
            any_missing = True
        print(f"  {col:<12} : {n}{flag}")
    print("  => " + ("All required fields complete." if not any_missing
                      else "Some required fields have missing values (flagged above)."))

    # Surface the documented caveats so they are impossible to miss.
    print("\nDocumented data-quality caveats:")
    print("  [completeness] " + config.COMPLETENESS_CAVEAT)
    print("  [magType]      " + config.MAGTYPE_CAVEAT)
    print(line + "\n")


def run() -> pd.DataFrame:
    df = clean(load_raw())
    save(df)
    summarize(df)
    return df


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    run()


if __name__ == "__main__":
    main()
