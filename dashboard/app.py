"""Streamlit dashboard — interactive exploration of Türkiye seismicity.

Runs over the SAME analytics layer as the notebooks (single source of truth):
every metric comes from ``src.analytics``; nothing is recomputed ad hoc here.

Descriptive / exploratory only — NOT earthquake prediction, NOT a hazard model.

Run locally from the project root:
    streamlit run dashboard/app.py
"""

import sys
import pathlib

import numpy as np
import pandas as pd
import streamlit as st
import plotly.graph_objects as go


# --- Project path bootstrap (so `from src import ...` works on Streamlit Cloud) ---
def _find_root(start: pathlib.Path) -> pathlib.Path:
    for d in [start, *start.parents]:
        if (d / "src" / "config.py").exists():
            return d
    return start


ROOT = _find_root(pathlib.Path(__file__).resolve())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import analytics as A  # noqa: E402
from src import config, geo  # noqa: E402

st.set_page_config(page_title="Türkiye Seismic Activity — EDA",
                   page_icon="🌍", layout="wide")

PRIMARY = "#C44E52"
ACCENT = "#4C72B0"


# --------------------------------------------------------------------------- #
# Data loading (cached)                                                         #
# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner="Loading earthquake catalog…")
def load_data() -> pd.DataFrame:
    df = A.load_enriched()
    # plain datetime (avoid tz surprises in widgets)
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df


@st.cache_data(show_spinner="Loading fault lines…")
def load_fault_segments():
    try:
        return A.fault_lines_lonlat(geo.load_faults())
    except Exception:
        return []  # map still works without the overlay


df = load_data()
fault_segments = load_fault_segments()
has_dist = A.has_fault_distance(df)

# --------------------------------------------------------------------------- #
# Header + framing                                                              #
# --------------------------------------------------------------------------- #
st.title("🌍 Seismic Activity in Türkiye — Exploratory Dashboard")
st.caption(
    "Descriptive exploration of recorded earthquakes (USGS FDSN, M≥3, 1970–2025, "
    "Türkiye and immediate surroundings). Fault lines: GEM Global Active Faults (CC-BY-SA)."
)
st.warning(
    "**This is NOT earthquake prediction.** Short-term prediction is not scientifically "
    "possible; no weather/pressure “precursors” are used here. This dashboard *describes* "
    "where, how deep, how strong, and how often earthquakes were recorded — it does not "
    "forecast future events or model hazard.",
    icon="⚠️",
)

# --------------------------------------------------------------------------- #
# Sidebar filters                                                               #
# --------------------------------------------------------------------------- #
st.sidebar.header("Filters")

mag_lo, mag_hi = float(df["mag"].min()), float(df["mag"].max())
mag_range = st.sidebar.slider("Magnitude", mag_lo, mag_hi, (mag_lo, mag_hi), 0.1)

yr_lo, yr_hi = int(df["time"].dt.year.min()), int(df["time"].dt.year.max())
year_range = st.sidebar.slider("Year", yr_lo, yr_hi, (yr_lo, yr_hi), 1)

bands = st.sidebar.multiselect(
    "Depth band", options=config.DEPTH_BIN_LABELS, default=config.DEPTH_BIN_LABELS
)

if has_dist:
    dmax = float(np.ceil(df["distance_to_fault_km"].max()))
    dist_range = st.sidebar.slider(
        "Distance to nearest mapped fault (km)", 0.0, dmax, (0.0, dmax), 1.0
    )

st.sidebar.markdown("---")
st.sidebar.caption(
    "Sources: USGS (public domain) · GEM Global Active Faults (CC-BY-SA 4.0). "
    "Every metric is computed by `src/analytics.py` (shared with the notebooks)."
)

# --------------------------------------------------------------------------- #
# Apply filters                                                                 #
# --------------------------------------------------------------------------- #
years = df["time"].dt.year
mask = (
    df["mag"].between(*mag_range)
    & years.between(*year_range)
    & df["depth_band"].isin(bands)
)
if has_dist:
    mask &= df["distance_to_fault_km"].between(*dist_range)
fdf = df[mask].copy()

if fdf.empty:
    st.warning("No events match the selected filters. Widen the ranges in the sidebar.")
    st.stop()

# --------------------------------------------------------------------------- #
# KPI strip                                                                     #
# --------------------------------------------------------------------------- #
bands_now = A.depth_band_counts(fdf)
pct_shallow = 100 * bands_now.iloc[0] / max(bands_now.sum(), 1)
k1, k2, k3, k4 = st.columns(4)
k1.metric("Events (filtered)", f"{len(fdf):,}", f"of {len(df):,}")
k2.metric("Max magnitude", f"{fdf['mag'].max():.1f}")
k3.metric("Shallow (<70 km)", f"{pct_shallow:.0f}%")
if has_dist:
    k4.metric("Median dist. to fault", f"{fdf['distance_to_fault_km'].median():.1f} km")
else:
    k4.metric("Median depth", f"{fdf['depth'].median():.0f} km")

# --------------------------------------------------------------------------- #
# Tabs                                                                          #
# --------------------------------------------------------------------------- #
tab_map, tab_mag, tab_depth, tab_time, tab_dist = st.tabs(
    ["🗺️ Map", "📈 Magnitude", "🪨 Depth", "📅 Over time", "📏 Distance to fault"]
)

# ---- Map ---------------------------------------------------------------------
with tab_map:
    show_faults = st.checkbox("Overlay GEM mapped active faults", value=True)
    lat0 = float(fdf["latitude"].mean())
    fig = go.Figure()
    if show_faults and fault_segments:
        first = True
        for xs, ys in fault_segments:
            fig.add_trace(go.Scattergl(
                x=xs, y=ys, mode="lines",
                line=dict(color="#555555", width=1), opacity=0.6,
                hoverinfo="skip", showlegend=first, name="Mapped faults"))
            first = False
    fig.add_trace(go.Scattergl(
        x=fdf["longitude"], y=fdf["latitude"], mode="markers",
        marker=dict(size=3 + (fdf["mag"] - 2.5) * 1.6, color=fdf["mag"],
                    colorscale="YlOrRd", showscale=True,
                    colorbar=dict(title="Mag"), opacity=0.6, line_width=0),
        text=fdf["place"],
        customdata=np.stack([fdf["mag"], fdf["depth"]], axis=-1),
        hovertemplate="%{text}<br>M%{customdata[0]:.1f} · depth %{customdata[1]:.0f} km"
                      "<br>(%{y:.2f}°N, %{x:.2f}°E)<extra></extra>",
        name="Earthquakes"))
    fig.update_yaxes(scaleanchor="x", scaleratio=1.0 / np.cos(np.deg2rad(lat0)))
    fig.update_layout(height=620, margin=dict(l=0, r=0, t=30, b=0),
                      xaxis_title="Longitude (°E)", yaxis_title="Latitude (°N)",
                      legend=dict(orientation="h", y=1.02, x=0))
    st.plotly_chart(fig, width="stretch")
    st.caption("Epicentres coloured by magnitude. Seismicity tracks the North & East "
               "Anatolian fault systems and the Aegean province.")

# ---- Magnitude ---------------------------------------------------------------
with tab_mag:
    c1, c2 = st.columns(2)
    edges, counts, centers = A.magnitude_histogram(fdf, bin_width=0.1)
    fig1 = go.Figure(go.Bar(x=centers, y=counts, marker_color=ACCENT))
    fig1.update_layout(title="Magnitude histogram (bin 0.1)", height=420,
                       xaxis_title="Magnitude", yaxis_title="Earthquakes")
    c1.plotly_chart(fig1, width="stretch")

    gr = A.gutenberg_richter(fdf, step=0.1)
    fig2 = go.Figure(go.Scatter(x=gr["magnitude"], y=gr["log10_n"], mode="markers",
                                marker=dict(color=ACCENT, size=6), name="cumulative"))
    subtitle = "Gutenberg–Richter (cumulative)"
    if len(fdf) >= 200:
        try:
            bv = A.estimate_b_value(fdf)
            xs = np.array(bv["fit_mag_range"])
            fig2.add_trace(go.Scatter(
                x=xs, y=bv["ls_intercept"] + bv["ls_slope"] * xs, mode="lines",
                line=dict(color=PRIMARY, width=2),
                name=f"slope ≈ {bv['ls_slope']:.2f}"))
            subtitle += f" — b-value-like slope ≈ {bv['ls_slope']:.2f}"
        except Exception:
            pass
    fig2.update_layout(title=subtitle, height=420,
                       xaxis_title="Magnitude (≥)", yaxis_title="log10(N ≥ M)")
    c2.plotly_chart(fig2, width="stretch")
    st.caption("⚠️ Magnitude types are mixed (md/mb/ml/mw*); some (e.g. mb) saturate at high "
               "magnitude, so values are not perfectly homogeneous.")

# ---- Depth -------------------------------------------------------------------
with tab_depth:
    c1, c2 = st.columns(2)
    d_edges, d_counts, d_centers, n_beyond = A.depth_histogram(fdf, bin_width=2.0, max_depth=100.0)
    fig1 = go.Figure(go.Bar(x=d_centers, y=d_counts, marker_color="#55A868"))
    fig1.update_layout(title="Hypocentral depth (0–100 km)", height=420,
                       xaxis_title="Depth (km)", yaxis_title="Earthquakes")
    c1.plotly_chart(fig1, width="stretch")

    bcnt = A.depth_band_counts(fdf)
    fig2 = go.Figure(go.Bar(x=list(bcnt.index), y=bcnt.values,
                            marker_color=["#55A868", "#DD8452", "#937860"]))
    fig2.update_layout(title="Events by depth band", height=420, yaxis_title="Earthquakes")
    c2.plotly_chart(fig2, width="stretch")
    st.caption("Türkiye is shallow-dominated (continental strike-slip/collision; no deep "
               "subduction). Note: USGS often fixes depth to 10 km when it is unconstrained.")

# ---- Over time ---------------------------------------------------------------
with tab_time:
    st.caption("⚠️ **Completeness caveat:** below M4 the catalog's completeness varies over "
               "time (a 1990s/2000s ingestion bulge). Only the **M≥4** series is reliable for "
               "trends — shown in red.")
    yr_sel = A.events_per_year(fdf)                       # whatever the filter selected
    yr_m4 = A.events_per_year(fdf[fdf["mag"] >= config.MIN_MAG_FOR_TRENDS])
    fig = go.Figure()
    if mag_range[0] < config.MIN_MAG_FOR_TRENDS:
        fig.add_trace(go.Scatter(x=yr_sel.index, y=yr_sel.values, mode="lines",
                                 line=dict(color="#BBBBBB", width=1.6),
                                 name="Selected (not trend-safe)"))
    fig.add_trace(go.Scatter(x=yr_m4.index, y=yr_m4.values, mode="lines",
                             line=dict(color=PRIMARY, width=2.4),
                             name="M≥4 (trend-safe)"))
    fig.update_layout(title="Events per year", height=460,
                      xaxis_title="Year", yaxis_title="Earthquakes",
                      legend=dict(orientation="h", y=1.02, x=0))
    st.plotly_chart(fig, width="stretch")

    dec = A.decade_completeness_table(fdf)
    st.markdown("**Events per decade** (M≥3 carries the artifact; M≥4 is trend-safe):")
    st.dataframe(dec, width="stretch")

# ---- Distance to fault -------------------------------------------------------
with tab_dist:
    if not has_dist:
        st.info("Run `python -m src.geo` to add fault distances.")
    else:
        st.caption("⚠️ GEM maps *major* active faults, not every structure — a large distance "
                   "means *no nearby **mapped** fault*, not *no fault*. Association, not hazard.")
        c1, c2 = st.columns(2)
        e, cnt, cen, beyond = A.distance_histogram(fdf, bin_width=2.0, max_km=60.0)
        med = float(fdf["distance_to_fault_km"].median())
        fig1 = go.Figure(go.Bar(x=cen, y=cnt, marker_color=ACCENT))
        fig1.add_vline(x=med, line=dict(color=PRIMARY, dash="dash"),
                       annotation_text=f"median {med:.1f} km")
        fig1.update_layout(title="Distance to nearest mapped fault", height=420,
                           xaxis_title="Distance (km)", yaxis_title="Earthquakes")
        c1.plotly_chart(fig1, width="stretch")

        bm = A.distance_by_magbin(fdf)
        fig2 = go.Figure(go.Bar(x=list(bm.index), y=bm["median"], marker_color="#937860"))
        fig2.update_layout(title="Median distance to fault by magnitude bin", height=420,
                           xaxis_title="Magnitude bin", yaxis_title="Median distance (km)")
        c2.plotly_chart(fig2, width="stretch")
        st.dataframe(bm.round(2), width="stretch")
