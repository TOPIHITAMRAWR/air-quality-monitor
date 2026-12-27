"""Open-Meteo Forecast dan Historical Weather, data per jam dalam UTC."""

import time
from datetime import datetime, timezone

from clean import SOURCE_ERRORS, hourly_times, number
from http_retry import error_name, get_json

FORECAST = "https://api.open-meteo.com/v1/forecast"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
PAST_HOURS = 24
# Nama API -> kolom SQLite, satuan, minimum, maksimum
FIELDS = {
    "temperature_2m": ("temperature_c", "°C", -100, 65),
    "relative_humidity_2m": ("humidity_pct", "%", 0, 100),
    "wind_speed_10m": ("wind_speed_ms", "m/s", 0, 150),
    "wind_direction_10m": ("wind_direction_deg", "°", 0, 360),
    "precipitation": ("precipitation_mm", "mm", 0, 1000),
    "surface_pressure": ("pressure_hpa", "hPa", 300, 1100),
}


def parse_hourly(city, payload, source):
    units = payload["hourly_units"]
    if payload["utc_offset_seconds"] != 0 or units["time"] != "unixtime":
        raise ValueError("Waktu respons bukan Unix UTC")
    hourly = payload["hourly"]
    times = hourly_times(hourly["time"])
    for key, (_, unit, _, _) in FIELDS.items():
        if units[key] != unit or not isinstance(hourly[key], list) or len(hourly[key]) != len(times):
            raise ValueError("Satuan atau panjang array cuaca salah")

    fetched_at = datetime.now(timezone.utc).isoformat()
    rows = []
    for i, ts in enumerate(times):
        # Jangan kunci jam yang belum tersedia dengan baris NULL.
        if any(hourly[key][i] is None for key in FIELDS):
            continue
        values = {column: number(hourly[key][i], low, high)
                  for key, (column, _, low, high) in FIELDS.items()}
        rows.append(dict(city=city, timestamp_utc=ts, source=source,
                         fetched_at=fetched_at, **values))
    return rows


def fetch_weather(city, coords, deadline, *, start=None, end=None):
    params = {
        "latitude": coords["lat"], "longitude": coords["lon"],
        "hourly": ",".join(FIELDS), "timezone": "UTC",
        "timeformat": "unixtime", "wind_speed_unit": "ms",
    }
    if start is not None:
        url, source = ARCHIVE, "historical"
        params.update(start_date=start.isoformat(), end_date=end.isoformat())
    else:
        url, source = FORECAST, "forecast"
        params.update(past_hours=PAST_HOURS, forecast_hours=1)

    payload = get_json(url, params, 8, deadline)
    try:
        return parse_hourly(city, payload, source)
    except SOURCE_ERRORS as exc:
        hourly = payload.get("hourly") if isinstance(payload, dict) else None
        arrays = hourly.values() if isinstance(hourly, dict) else ()
        count = max((len(a) for a in arrays if isinstance(a, list)), default=0)
        raise InvalidBatch(count) from exc


class InvalidBatch(ValueError):
    """Array tidak dapat dipasangkan dengan aman."""


def checked_weather(run, city, coords, deadline, *, air_hour=None, start=None, end=None,
                    missing=None):
    label = f"Open-Meteo {city}"
    if start is None:
        hour = int(time.time()) // 3600 * 3600
        expected = set(range(hour - PAST_HOURS * 3600, hour + 1, 3600))
    else:
        label += f" {start} s/d {end}"
        expected = missing
    try:
        rows = fetch_weather(city, coords, deadline, start=start, end=end)
    except SOURCE_ERRORS as exc:
        rejected = exc.args[0] if isinstance(exc, InvalidBatch) else 0
        run.record("weather", missing=len(expected), rejected=rejected)
        run.error(f"{label}: {error_name(exc)}")
        return []

    # Arsip berisi hari penuh termasuk jam yang sudah tersimpan atau belum terjadi.
    valid = [row for row in rows if row["timestamp_utc"] in expected]
    rejected = len(rows) - len(valid) if start is None else 0
    available = {row["timestamp_utc"] for row in valid}
    gaps = expected - available
    if air_hour is not None:
        gaps.update({air_hour} - available)
    run.record("weather", valid=len(valid), missing=len(gaps), rejected=rejected)
    if gaps or rejected:
        detail = " (jam OWM hilang)" if air_hour in gaps else ""
        run.error(f"{label}: {len(gaps)} jam hilang, {rejected} ditolak{detail}")
    return valid
