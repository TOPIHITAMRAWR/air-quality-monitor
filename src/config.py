"""
Konfigurasi proyek: API key, daftar kota, path database.

PENTING: jangan hardcode API key di sini. Simpan sebagai environment variable
(lokal: file .env, GitHub Actions: repo secret bernama OWM_API_KEY).
"""

import json
import os
from pathlib import Path

# --- API ---
OWM_API_KEY = os.environ.get("OWM_API_KEY", "")
OWM_BASE_URL = "https://api.openweathermap.org/data/2.5/air_pollution"

ROOT = Path(__file__).resolve().parents[1]
with (ROOT / "config" / "cities.json").open(encoding="utf-8") as f:
    CITY_REGISTRY = json.load(f)

CITIES = {
    row["city"]: {"lat": row["lat"], "lon": row["lon"]}
    for row in CITY_REGISTRY
}
if len(CITIES) != len(CITY_REGISTRY):
    raise ValueError("Nama kota duplikat di cities.json")

# --- Database ---
DB_PATH = str(ROOT / "data" / "air_quality.db")
