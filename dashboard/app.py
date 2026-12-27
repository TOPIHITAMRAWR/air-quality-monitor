"""Monitor kualitas udara Indonesia · M3."""
import sqlite3
import time

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Monitor Kualitas Udara Indonesia", layout="wide")

from components.forecast_tab import render_forecast_tab
from components.map_view import render_map
from components.sidebar import controls
from components.summary_cards import render_summary_cards
from components.trend_chart import heatmap, insight, render_trend_chart, statistics
from utils.data import ARTIFACTS, POLLUTANTS, history, overview, runs
from utils.theme import load_css


def main():
    load_css()
    st.title("Kualitas udara Indonesia")
    st.caption("Semua kota menggunakan WIB (UTC+7) · Periode dihitung mundur dari observasi terakhir tiap kota.")
    try:
        snapshot = overview()
    except (sqlite3.Error, pd.errors.DatabaseError):
        st.warning("Observasi udara belum dapat dibaca.")
        snapshot = pd.DataFrame()
    cities = {path.stem for path in ARTIFACTS.glob("*.json")}
    if not snapshot.empty:
        cities.update(snapshot.city)
    if not cities:
        st.info("Belum ada observasi atau artefak prediksi.")
        return

    analyst, city, days = controls(sorted(cities))
    now = time.time()
    df = pd.DataFrame()
    if not snapshot.empty:
        latest = snapshot.groupby("city").tail(1)
        selected = latest.loc[latest.city == city]
        if not selected.empty:
            end = int(selected.timestamp_utc.iloc[0])
            try:
                df = history(city, end, days, analyst)
            except (sqlite3.Error, pd.errors.DatabaseError):
                st.warning(f"Riwayat observasi {city} belum dapat dibaca.")
            insight(selected.iloc[0], df, now, days, analyst)
        render_summary_cards(snapshot, city, now)
    if snapshot.empty or selected.empty:
        st.info(f"Belum ada observasi untuk {city}.")

    labels = ["Peta", "Tren & pola", "Prediksi PM2.5"]
    if analyst:
        labels += ["Statistik", "Pipeline"]
    tabs = st.tabs(labels)
    with tabs[0]:
        if snapshot.empty:
            st.info("Belum ada titik peta.")
        else:
            render_map(latest, now)
            st.caption("Diameter titik 8–28 px untuk PM2.5 0–100 µg/m³. "
                       "Perbesar peta untuk memisahkan titik yang berdekatan. Arahkan kursor untuk detail.")
    with tabs[1]:
        if df.empty:
            st.info("Riwayat belum tersedia.")
        else:
            pollutant = st.selectbox("Polutan untuk tren, pola dan statistik", list(POLLUTANTS),
                                     format_func=POLLUTANTS.get)
            if df[pollutant].notna().any():
                render_trend_chart(df, pollutant, days)
                heatmap(df, pollutant)
            else:
                st.info("Polutan ini belum memiliki sampel.")
            st.download_button("Unduh CSV", df.to_csv(index=False).encode("utf-8-sig"),
                               f"{city}-{days}hari.csv", "text/csv")
    with tabs[2]:
        render_forecast_tab(city, analyst)
    if analyst:
        with tabs[3]:
            if df.empty or not df[pollutant].notna().any():
                st.info("Belum ada sampel untuk analisis.")
            else:
                statistics(df, pollutant)
        with tabs[4]:
            log = runs()
            if log.empty:
                st.info("Riwayat pipeline belum tersedia.")
            else:
                st.caption("Maksimal 20 eksekusi terakhir · Waktu mengikuti offset asli log pipeline.")
                st.dataframe(log, hide_index=True, use_container_width=True)


main()
