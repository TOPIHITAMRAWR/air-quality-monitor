"""Tren, acuan rata-rata harian, dan statistik deskriptif."""
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils.data import POLLUTANTS, STALE_HOURS, WEATHER
from utils.theme import CATEGORIES, category, chart, palette, time_series_chart

# PM2.5, µg/m³, periode 24 jam.
WHO_24H = 15
NATIONAL_24H = 55
WHO_URL = "https://iris.who.int/bitstream/handle/10665/345329/9789240034228-eng.pdf#page=112"
PP_URL = "https://lh.gunungkidulkab.go.id/wp-content/uploads/2024/08/85Lampiran-VII-Salinan-PP-Nomor-22-Tahun-2021.pdf"


def daily_means(df, days):
    # Query mencakup (awal, akhir]. Kedua tanggal batas hanya tercakup sebagian.
    end = df.wib.max()
    start = end - pd.Timedelta(days=days)
    hourly = df.set_index("wib").pm2_5.resample("h").mean()
    daily = hourly.resample("D").agg(["mean", "count"])
    full = (daily.index > start) & (daily.index < end.normalize())
    return daily.loc[full & (daily["count"] >= 6)]


def insight(last, df, now, days, analyst):
    stale = now - last.timestamp_utc > STALE_HOURS * 3600
    if stale:
        st.warning(f"Data terakhir {last.city}: {last.wib:%d/%m/%Y %H:%M} WIB "
                   f"(lebih dari {STALE_HOURS} jam lalu)")
    city = escape(last.city)
    if not analyst:
        key = category(last.aqi)
        advice = {
            "good": "Periksa kualitas udara terkini sebelum berolahraga di luar.",
            "moderate": "Jika sensitif terhadap polusi, pilih waktu dengan udara lebih bersih.",
            "bad": "Kurangi aktivitas berat di luar, terutama jika sensitif terhadap polusi.",
            "muted": "AQI belum tersedia. Periksa informasi udara setempat.",
        }
        label = "Kategori terakhir" if stale else "Kategori"
        st.markdown(f'<div class="insight"><b>{city}</b> · {label} {CATEGORIES[key]} · '
                    f'{advice[key]}</div>', unsafe_allow_html=True)
    if stale or df.empty:
        return
    date = last.wib.normalize() - pd.Timedelta(days=1)
    daily = daily_means(df, days)
    if date in daily.index:
        mean = daily.at[date, "mean"]
        reference = ("di atas kedua acuan" if mean > NATIONAL_24H else
                     "di atas pedoman WHO" if mean > WHO_24H else "di bawah atau sama dengan pedoman WHO")
        st.caption(f"{last.city} · Rerata PM2.5 pada {date:%d/%m/%Y} WIB "
                   f"({daily.at[date, 'count']} jam teramati) {reference}.")


def render_trend_chart(df, pollutant, days):
    label = POLLUTANTS[pollutant]
    colors = palette()
    fig = go.Figure()
    fig.add_scatter(x=df.wib, y=df[pollutant], mode="lines+markers", marker_size=4,
                    name=label, line_color=colors["accent"])
    if pollutant == "pm2_5":
        daily = daily_means(df, days)
        if not daily.empty:
            fig.add_scatter(x=daily.index + pd.Timedelta(hours=12), y=daily["mean"], mode="markers",
                            customdata=daily["count"], name="Rerata harian",
                            hovertemplate="%{y:.2f} µg/m³ · %{customdata} jam teramati<extra></extra>",
                            marker=dict(symbol="diamond", size=9, color=colors["ink"]))
        for name, value, color in [("WHO", WHO_24H, "good"), ("Nasional", NATIONAL_24H, "bad")]:
            fig.add_hline(y=value, line_dash="dot", line_color=colors[color],
                          annotation_text=f"{name} · {value}", annotation_position="bottom left")
    fig.update_layout(hovermode="x unified")
    time_series_chart(fig)
    if pollutant == "pm2_5":
        st.caption(f"Acuan PM2.5 untuk rerata 24 jam · [WHO 2021]({WHO_URL}) {WHO_24H} µg/m³ "
                   f"(persentil ke-99 tahunan) · [PP 22/2021 Lampiran VII]({PP_URL}) {NATIONAL_24H} µg/m³. "
                   "Berlian menunjukkan rerata untuk hari WIB yang tercakup penuh dengan minimal 6 jam teramati. "
                   "Tanggal awal dan akhir hanya menampilkan observasi. "
                   "Pembacaan sesaat tidak menentukan kepatuhan.")


def heatmap(df, pollutant):
    table = df.pivot_table(index=df.wib.dt.strftime("%Y-%m-%d"), columns=df.wib.dt.hour,
                           values=pollutant, aggfunc="mean").reindex(columns=range(24))
    colors = palette()
    fig = go.Figure(go.Heatmap(x=list(range(24)), y=table.index, z=table.values,
                              colorscale=[colors["good"], colors["moderate"], colors["bad"]],
                              xgap=2, ygap=2, hoverongaps=False, colorbar_title="µg/m³",
                              hovertemplate="%{y} · %{x}:00 WIB<br>%{z:.2f} µg/m³<extra></extra>"))
    fig.update_layout(margin=dict(l=96, r=32, t=32, b=68))
    fig.update_xaxes(dtick=1, title="Jam WIB", automargin=True, title_standoff=14)
    fig.update_yaxes(type="category", autorange="reversed", automargin=True)
    chart(fig, max(300, 24 * len(table) + 100))
    st.caption(f"Rerata {POLLUTANTS[pollutant]} per jam dan tanggal WIB · Sel kosong berarti tidak ada sampel.")


def statistics(df, pollutant):
    values = df[pollutant]
    st.subheader(f"Anomali {POLLUTANTS[pollutant]}")
    st.caption("Titik dengan |z| ≥ 3 terhadap rata-rata dan simpangan baku sampel pada periode pilihan.")
    deviation = values.std()
    if pd.isna(deviation) or deviation == 0:
        st.info("Variasi atau jumlah sampel belum cukup.")
    else:
        z = (values - values.mean()) / deviation
        outliers = df.assign(z=z).loc[z.abs() >= 3, ["wib", pollutant, "z"]]
        if outliers.empty:
            st.caption("Tidak ada titik yang melewati ambang.")
        else:
            st.dataframe(outliers, hide_index=True, use_container_width=True)

    st.subheader("Korelasi cuaca")
    rows = []
    for field, name in WEATHER.items():
        if field not in df:
            continue
        pairs = df[[pollutant, field]].dropna().astype(float)
        if len(pairs) >= 3 and pairs.nunique().min() > 1:
            rows.append({"Cuaca": name, "n": len(pairs), "Pearson r": pairs.corr().iloc[0, 1]})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    else:
        st.info("Belum ada pasangan data cuaca yang cukup dan bervariasi.")
    st.caption("Pencocokan per jam UTC · Minimal tiga pasangan valid per variabel. Korelasi tidak menunjukkan sebab akibat.")
