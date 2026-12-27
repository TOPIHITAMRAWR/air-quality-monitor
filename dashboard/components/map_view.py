import pandas as pd
import plotly.graph_objects as go

from utils.data import POLLUTANTS, STALE_HOURS
from utils.theme import CATEGORIES, COLORS, category, chart


def marker_size(pm):
    # Luas bertambah linear terhadap konsentrasi hingga 100 µg/m³.
    value = min(100, max(0, pm)) if pd.notna(pm) else 0
    return (8**2 + (28**2 - 8**2) * value / 100) ** 0.5


def render_map(latest, now):
    modern = hasattr(go, "Scattermap")
    scatter = go.Scattermap if modern else go.Scattermapbox
    fig = go.Figure()
    for row in latest.sort_values("pm2_5", ascending=False).itertuples():
        key = category(row.aqi)
        stale = " · Usang" if now - row.timestamp_utc > STALE_HOURS * 3600 else ""
        details = [f"<b>{row.city}</b> · {CATEGORIES[key]}",
                   f"{row.wib:%d/%m/%Y %H:%M} WIB{stale}",
                   f"Lat {row.lat} · Lon {row.lon}",
                   f"AQI {int(row.aqi)}" if pd.notna(row.aqi) else "AQI N/A"]
        for column, label in POLLUTANTS.items():
            value = getattr(row, column)
            details.append(f"{label} {value:.2f} µg/m³" if pd.notna(value) else f"{label} N/A")
        diameter = marker_size(row.pm2_5)
        # Scattermap tidak menyediakan marker.line. Lingkaran dasar memberi tepi 1 px.
        fig.add_trace(scatter(lon=[row.lon], lat=[row.lat], mode="markers", showlegend=False,
                              marker=dict(size=diameter + 2, color=COLORS["bg"]), hoverinfo="skip"))
        fig.add_trace(scatter(lon=[row.lon], lat=[row.lat], mode="markers", showlegend=False,
                              marker=dict(size=diameter, color=COLORS[key], opacity=0.94),
                              hovertemplate="<br>".join(details) + "<extra></extra>"))
    for key in ("good", "moderate", "bad"):
        fig.add_trace(scatter(lat=[None], lon=[None], mode="markers", name=CATEGORIES[key],
                              marker=dict(size=12, color=COLORS[key])))
    layout = dict(style="carto-darkmatter", center=dict(lat=-2.4, lon=118), zoom=3.1)
    fig.update_layout(**{"map" if modern else "mapbox": layout})
    chart(fig, 410)
