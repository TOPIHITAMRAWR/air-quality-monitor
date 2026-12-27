import math
import time

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils.data import artifact, wib
from utils.theme import palette, time_series_chart


def render_forecast_tab(city, analyst):
    obj = artifact(city)
    if obj.get("status") == "insufficient_history":
        st.info(f"{city} · insufficient_history · riwayat belum mencapai 14 hari.")
        return
    if obj.get("status") != "ok" or not obj.get("forecast"):
        st.info("Artefak prediksi belum tersedia atau tidak dapat dibaca.")
        return
    points = pd.DataFrame(obj["forecast"])
    x, y = wib(points.timestamp_utc), points.pm2_5
    if points.timestamp_utc.max() < time.time():
        st.warning("Prediksi usang. Seluruh waktu prediksi sudah berlalu.")
    model = obj.get("model")
    origin = obj.get("origin_utc")
    if origin is not None:
        start = wib(pd.Series([origin])).iloc[0]
        st.caption(f"Prediksi PM2.5 untuk 24 jam sejak {start:%d/%m/%Y %H:%M} WIB · Langkah 3 jam")
    metrics = obj.get("metrics") or {}
    error = metrics.get(model, {}).get("validation", {}).get("rmse")
    fig = go.Figure()
    colors = palette()
    if isinstance(error, (float, int)) and math.isfinite(error) and error >= 0:
        fig.add_scatter(x=x, y=(y - error).clip(lower=0), mode="lines", line_width=0,
                        showlegend=False, hoverinfo="skip")
        fig.add_scatter(x=x, y=y + error, mode="lines", line_width=0, fill="tonexty",
                        fillcolor=colors["glow"], name="estimasi pita residual RMSE", hoverinfo="skip")
        st.caption("Pita ±1 RMSE validasi dengan batas bawah 0. Pita ini bukan interval posterior parametrik.")
    fig.add_scatter(x=x, y=y, name="PM2.5", mode="lines+markers", line_color=colors["accent"])
    time_series_chart(fig)
    if analyst:
        st.caption(f"Model terpilih berdasarkan MAE validasi terendah: {model or 'N/A'} · "
                   f"Bin cuaca 3 jam: {obj.get('weather_bins', 'N/A')}")
        rows = [{"model": name, "split": split, **scores}
                for name, splits in metrics.items() for split, scores in splits.items()]
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
            st.caption("MAE dan RMSE dalam µg/m³ · MAPE dalam % · n dan n_mape menunjukkan ukuran sampel.")
            st.caption("MAE dan RMSE menjadi metrik utama karena MAPE membesar saat PM2.5 aktual "
                       "mendekati nol. ETS menyamai naive ketika α optimal = 1.0.")
            with st.expander("Data evaluasi mentah (JSON)"):
                st.json(metrics)
