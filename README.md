# Türkiye Seismic Activity — Exploratory Data Analysis

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://turkiye-seismic-analysis-fdbhnfcynlcrgi8p8kg7bp.streamlit.app/)

**Live dashboard:** https://turkiye-seismic-analysis-fdbhnfcynlcrgi8p8kg7bp.streamlit.app/

> **This project is a DESCRIPTIVE / EXPLORATORY analysis of recorded seismic
> activity in Türkiye. It is NOT earthquake prediction.**
>
> The scientific consensus is that short-term earthquake prediction is not
> currently possible. Claims of "precursors" based on weather, air pressure,
> sea temperature, animal behaviour and similar signals are not supported by
> evidence and have **no place in this project**. Nothing here forecasts when,
> where, or how large a future earthquake will be. The goal is to *describe*
> the historical instrumental record: where earthquakes have occurred, how
> their magnitudes and depths are distributed, how recorded activity varies
> over time, and (in a later phase) how events relate to mapped active faults.

---

## Data source

| | |
|---|---|
| **Source** | [USGS FDSN Event API](https://earthquake.usgs.gov/fdsnws/event/1/) |
| **License** | Public domain (U.S. Geological Survey) — free to use and redistribute |
| **Access** | Open REST API, no key required |
| **Format** | CSV (also offers GeoJSON / QuakeML) |

USGS was chosen as the primary source for a portfolio project because it is the
cleanest to reproduce (a single documented REST call), is unambiguously public
domain, and is consistent enough over time for the analysis below.

**Other Türkiye seismological sources (noted, not used here):**

- **Kandilli Observatory and Earthquake Research Institute (KOERI / Boğaziçi
  University)** is Türkiye's historical seismological authority. Its catalog is
  effectively scrape-only (no event API) and carries a non-commercial,
  attribution-required license, so it is not used as the programmatic source.
- **AFAD (Disaster and Emergency Management Authority)** runs a dense national
  network and has substantially better coverage of *small* earthquakes (M<4)
  inside Türkiye than the global USGS catalog. AFAD is a candidate for an
  optional later enrichment phase, but it requires paged requests and has no
  formal open-data license document, so USGS is used for the reproducible core.

## Scope

| Parameter | Value |
|---|---|
| Region | Türkiye bounding box: lat **35.8 – 42.1**, lon **25.9 – 44.8** |
| Time window | **1970-01-01 → 2025-12-31** (instrumental era) |
| Magnitude | **M ≥ 3.0** (~13,000 events — a single query, under the 20k FDSN cap) |
| Core fields | time, latitude, longitude, depth, mag, magType, place, id, net, status |

Pre-1970 records exist back to ~1900 but are too sparse and heterogeneous for
quantitative analysis, so the window starts at 1970.

## Known data-quality caveats

These are documented up front and surfaced by the pipeline rather than hidden:

1. **Catalog-completeness bulge (time trends).** For small events (M<4) the
   USGS catalog's completeness for Türkiye is *not* uniform over time — there is
   a pronounced 1990s/2000s bulge in events-per-decade at M≥3 that reflects
   which contributing catalogs USGS ingested, **not** a real change in
   seismicity. **Any time-trend chart should be restricted to M ≥ 4.0.**
2. **Mixed magnitude types.** Magnitudes are reported in several types — in this
   M≥3 catalog mostly duration `md` and body-wave `mb`, with local `ml` and
   moment-magnitude variants (`mw` / `mwr` / `mww` / `mwc`) for larger events.
   These are computed differently and some (notably `mb`) saturate at high
   magnitude, so values are not perfectly homogeneous across the catalog;
   cross-type magnitude comparisons need care.
3. **Fixed-depth default (10 km).** USGS pins depth to a default of 10 km when it
   is poorly constrained, producing a spike at exactly 10 km (the median depth).
   Fine depth structure should therefore be read with care.
4. **Place-label encoding (~22%).** In the USGS *source*, about 22% of `place`
   strings have Turkish-only characters (ı, İ, ş, ğ) replaced by a literal `?`
   (e.g. *Do?ubayaz?t* for *Doğubayazıt*). This is upstream at USGS and is
   **cosmetic** — it affects only the `place` label, never coordinates, depth or
   magnitude.
5. **Bounding box spills over the border.** The study area is a rectangle, so it
   includes some events just outside Türkiye — most visibly in the Aegean
   (Greece), and also near Iraq, Syria, Armenia and Georgia. They are identifiable
   via the `place` field and are kept; read the catalog as *"Türkiye and immediate
   surroundings."*

## Fault data & distance-to-fault (geospatial layer)

Active-fault lines come from the [**GEM Global Active Faults Database**](https://github.com/GEMScienceTools/gem-global-active-faults)
(harmonized GeoJSON, EPSG:4326), clipped to the study area. For each earthquake we compute the
**distance to the nearest mapped active fault** by reprojecting both layers to a metric CRS
(**UTM zone 36N**, EPSG:32636) so distances are true kilometres, then taking a nearest spatial
join. The result is stored as the derived field `distance_to_fault_km`.

**License — GEM is CC-BY-SA 4.0** (*Styron & Pagani, 2020*). Attribution is required, and the
**ShareAlike** clause applies *if the fault layer is redistributed*. This project **uses** the
data for analysis and does **not** re-host the GEM dataset; only a small clipped subset is
cached locally for reproducibility. Earthquake data (USGS) is public domain.

> **Honest limits of the fault analysis.** GEM maps *major* active faults, not every structure.
> A large distance means *"no nearby **mapped** fault,"* **not** *"no fault."* Combined with
> epicentre location error and border events, this is a **descriptive spatial association**,
> **not** a hazard model and **not** prediction.

## Pipeline

```
src/config.py     # study area, window, thresholds, paths, field lists, caveats
src/fetch.py      # USGS FDSN fetch (CSV, UTF-8, OS-trust-store TLS) -> data/raw/
src/clean.py      # parse + cast + derived fields + QA -> data/processed/ (CSV + Parquet)
src/geo.py        # GEM faults fetch/clip + distance-to-fault enrichment -> data/processed/
src/analytics.py  # single source of truth for every metric (notebooks + dashboard import this)
```

Run from the project root:

```bash
pip install -r requirements.txt
python -m src.fetch     # downloads the raw catalog to data/raw/
python -m src.clean     # cleans + derives fields, writes data/processed/, prints a QA summary
python -m src.geo       # downloads/clips GEM faults, adds distance_to_fault_km -> enriched output
```

Derived fields: `year`, `decade`, `mag_bin` (3.0-3.9 / 4.0-4.9 / 5.0-5.9 / 6.0+),
`depth_band` (shallow <70 km / intermediate 70-300 km / deep >300 km), and
`distance_to_fault_km`.

Outputs (`data/`) are git-ignored and regenerated by the pipeline — **except** the small
`turkiye_earthquakes_enriched.parquet` and `gem_faults_turkiye.geojson`, which are committed
(via `.gitignore` exceptions) so the deployed dashboard has data without re-running the pipeline.

## Notebooks

- `notebooks/01_eda.ipynb` — descriptive EDA: magnitude (Gutenberg–Richter), depth, geographic
  distribution, activity over time (the M≥3-vs-M≥4 completeness story), notable events.
- `notebooks/02_geospatial.ipynb` — distance-to-fault: distribution, by-magnitude association,
  and the earthquakes-over-faults overlay map.

## Dashboard

```bash
streamlit run dashboard/app.py
```

Interactive exploration over the **same** `src/analytics.py` layer (single source of truth):
sidebar filters (magnitude, year, depth band, distance-to-fault), a KPI strip, and tabs for
Map (with optional fault overlay), Magnitude, Depth, Over-time (defaults to the trend-safe M≥4
view), and Distance-to-fault. The catalog-completeness and magnitude-type caveats are shown in
context. Empty filter selections are handled gracefully.

**Deployment data:** `data/processed` is git-ignored, so for Streamlit Cloud the cleaned
**enriched Parquet** and the clipped **fault GeoJSON** are committed via `.gitignore` exceptions
(both are small). This is simpler and more robust than rebuilding from the live APIs on each
cold start.

**Live dashboard:** **[turkiye-seismic-analysis.streamlit.app](https://turkiye-seismic-analysis-fdbhnfcynlcrgi8p8kg7bp.streamlit.app/)** (Streamlit Community Cloud).

## Tech stack

- **Data & analysis:** Python, pandas, NumPy, PyArrow (Parquet)
- **Geospatial:** GeoPandas, Shapely, pyproj, pyogrio (UTM 36N distance math)
- **Visualization:** Matplotlib, seaborn (notebooks); Plotly (dashboard)
- **Notebooks:** Jupyter / nbformat
- **Dashboard:** Streamlit
- **Networking/TLS:** Requests, with `truststore` (OS trust store — verification
  is never disabled)

## Status

- [x] Phase 1 — source discovery (USGS vs AFAD vs Kandilli; fault-line scoping)
- [x] Phase 2 — project skeleton + reproducible USGS fetch/clean pipeline
- [x] Phase 3 — exploratory analysis notebook (`01_eda.ipynb`)
- [x] Phase 4 — geospatial distance-to-fault (GEM database) + Streamlit dashboard
- [ ] Optional — AFAD small-magnitude enrichment (denser M<4 coverage)

## Attribution

- **Earthquakes:** U.S. Geological Survey (USGS) — public domain.
- **Active faults:** GEM Foundation, *Global Active Faults Database*, CC-BY-SA 4.0
  (Styron, R. & Pagani, M., 2020, *Earthquake Spectra* 36(1_suppl):160–180).

## License

- **Code** (this repository: `src/`, `notebooks/`, `dashboard/`) — **MIT License**,
  © 2026 CoreLogicLabs. See [LICENSE](LICENSE).
- **Earthquake data** (USGS) — public domain.
- **Bundled fault data** (`data/raw/gem_faults_turkiye.geojson`, derived from the GEM
  Global Active Faults Database) — **CC-BY-SA 4.0**, © GEM Foundation. This file and any
  redistributed derivative of it remain under CC-BY-SA 4.0 (the **ShareAlike** term), not
  MIT. The MIT license covers the project's code only.
