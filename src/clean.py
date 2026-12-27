"""Validasi data masuk tanpa mengubah riwayat SQLite."""

import math
import time
from datetime import datetime, timezone

import requests

# Tangani kegagalan jaringan dan format data per kota. Error SQLite harus diteruskan.
SOURCE_ERRORS = (requests.RequestException, ValueError, TypeError, LookupError, OverflowError)


def number(value, minimum=0, maximum=math.inf):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not minimum <= value <= maximum):
        raise ValueError("Angka kosong atau di luar rentang")
    return value


def unix_seconds(value):
    if type(value) is not int or not 946684800 <= value < 4102444800:  # 2000–2099
        raise ValueError("Timestamp harus dalam detik Unix")
    return value


def air_reading(city, coords, payload):
    if not isinstance(payload["list"], list) or len(payload["list"]) != 1:
        raise ValueError("Diperlukan satu pengukuran OWM")
    item = payload["list"][0]
    timestamp = unix_seconds(item["dt"])
    now = time.time()
    if not now - 86400 <= timestamp <= now + 300:
        raise ValueError("Pengukuran OWM di luar rentang waktu fetch")
    aqi = item["main"]["aqi"]
    if type(aqi) is not int or not 1 <= aqi <= 5:
        raise ValueError("AQI tidak valid")
    pollutants = {
        key: number(item["components"][key])
        for key in ("pm2_5", "pm10", "co", "no2", "o3", "so2")
    }
    return dict(city=city, **coords, timestamp_utc=timestamp,
                fetched_at=datetime.now(timezone.utc).isoformat(), aqi=aqi, **pollutants)


def hourly_times(times):
    if not isinstance(times, list) or not times:
        raise ValueError("Waktu cuaca kosong")
    for i, ts in enumerate(times):
        if unix_seconds(ts) % 3600 or (i and ts <= times[i - 1]):
            raise ValueError("Jam UTC tidak berurutan atau duplikat")
    return times
