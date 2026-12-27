"""Akses baca-saja untuk snapshot M1 dan artefak M2."""
import json
import sqlite3
from contextlib import closing
from datetime import timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1].parent
DB = ROOT / "data" / "air_quality.db"
ARTIFACTS = ROOT / "data" / "artifacts"
WIB = timezone(timedelta(hours=7))
STALE_HOURS = 6
POLLUTANTS = {"pm2_5": "PM2.5", "pm10": "PM10", "co": "CO",
              "no2": "NO₂", "o3": "O₃", "so2": "SO₂"}
WEATHER = {"temperature_c": "Suhu (°C)", "humidity_pct": "Kelembapan (%)",
           "wind_speed_ms": "Angin (m/s)", "precipitation_mm": "Hujan (mm)",
           "pressure_hpa": "Tekanan (hPa)"}


def query(sql, params=()):
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        return pd.read_sql_query(sql, db, params=params)


def wib(seconds):
    # Plotly menerima waktu dinding WIB agar browser tidak mengonversi ulang.
    return pd.to_datetime(seconds, unit="s", utc=True).dt.tz_convert(WIB).dt.tz_localize(None)


@st.cache_data(ttl=300)
def overview():
    if not DB.is_file():
        return pd.DataFrame()
    # Jendela per kota tetap memperlihatkan kota yang berhenti mengirim data.
    df = query("""
        WITH latest AS (
          SELECT city, MAX(timestamp_utc) AS last_ts FROM air_quality_readings GROUP BY city
        )
        SELECT a.city, lat, lon, timestamp_utc, aqi, pm2_5, pm10, co, no2, o3, so2
        FROM latest JOIN air_quality_readings a ON a.city = latest.city
        WHERE timestamp_utc BETWEEN last_ts - 86400 AND last_ts
        ORDER BY a.city, timestamp_utc
    """)
    df["wib"] = wib(df.timestamp_utc)
    return df


@st.cache_data(ttl=300, max_entries=12)
def history(city, end, days, analyst):
    bounds = (city, end - days * 86400, end)
    window = " WHERE city = ? AND timestamp_utc > ? AND timestamp_utc <= ? ORDER BY timestamp_utc"
    df = query("SELECT city, timestamp_utc, aqi, pm2_5, pm10, co, no2, o3, so2 "
               "FROM air_quality_readings" + window, bounds)
    df["wib"] = wib(df.timestamp_utc)
    if analyst:
        try:
            # View M1 menyelaraskan observasi ke awal jam dan memilih satu sumber.
            weather = query("SELECT timestamp_utc, weather_source, temperature_c, humidity_pct, "
                            "wind_speed_ms, precipitation_mm, pressure_hpa FROM air_quality_weather"
                            + window, bounds)
        except (sqlite3.Error, pd.errors.DatabaseError):
            return df
        df = df.merge(weather, how="left", on="timestamp_utc")
    return df


@st.cache_data(ttl=120)
def runs():
    if not DB.is_file():
        return pd.DataFrame()
    try:
        df = query("SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT 20")
    except (sqlite3.Error, pd.errors.DatabaseError):
        return pd.DataFrame()
    if "validation_summary" not in df:
        df["validation_summary"] = "-"
    else:
        df["validation_summary"] = df.validation_summary.fillna("").str.strip().replace("", "-")
    return df


@st.cache_data(ttl=300, max_entries=32)
def artifact(city):
    try:
        obj = json.loads((ARTIFACTS / f"{city}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) and obj.get("city") == city else {}
