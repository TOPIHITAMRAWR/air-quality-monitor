from html import escape

import pandas as pd
import streamlit as st

from components.live_conditions import sparkline
from utils.data import STALE_HOURS
from utils.theme import CATEGORIES, COLORS, category


def render_summary_cards(df, city, now):
    cards = []
    for name, group in df.groupby("city"):
        row = group.iloc[-1]
        key = category(row.aqi)
        aqi = str(int(row.aqi)) if pd.notna(row.aqi) else "N/A"
        pm = f"{row.pm2_5:.2f}" if pd.notna(row.pm2_5) else "N/A"
        stale = now - row.timestamp_utc > STALE_HOURS * 3600
        stamp = row.wib.strftime("%d/%m/%Y · %H:%M")
        status = '<span class="stale">Usang · </span>' if stale else ""
        focus = "focus" if name == city else ""
        cards.append(
            f'<article class="tile {focus}"><div class="row"><b>{escape(name)}</b>'
            f'<span class="badge" style="background:var(--{key});color:{COLORS["bg"]}">{CATEGORIES[key]}</span></div>'
            f'<div class="note">{status}{stamp}</div><br><div class="row">'
            f'<div><div class="note">AQI</div><strong>{aqi}</strong></div>'
            f'<div><div class="note">PM2.5 · µg/m³</div><strong>{pm}</strong></div></div>'
            f'{sparkline(group)}</article>'
        )
    st.markdown(f'<div class="grid">{"".join(cards)}</div>', unsafe_allow_html=True)
    st.caption("OpenWeather AQI 1 Baik · 2 Sedang · 3–5 Tidak Sehat. "
               "Penggabungan AQI 3–5 sebagai Tidak Sehat adalah kebijakan konservatif dashboard. "
               f"Grafik mini PM2.5 hingga 24 jam · Δ dari observasi sebelumnya · Usang jika > {STALE_HOURS} jam.")
