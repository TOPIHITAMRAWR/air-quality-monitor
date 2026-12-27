"""Fetch OWM lalu Open-Meteo. Kode keluar 3 khusus kegagalan total sumber utama."""

import argparse
import time

import requests

from clean import SOURCE_ERRORS, air_reading
from config import CITIES, OWM_API_KEY, OWM_BASE_URL
from database import PipelineRun, get_connection, init_db, insert_reading, insert_weather
from http_retry import error_name, get_json
from weather import checked_weather


def fetch_city(city_name, lat, lon):
    coords = {"lat": lat, "lon": lon}
    payload = get_json(OWM_BASE_URL, {**coords, "appid": OWM_API_KEY}, 10, time.monotonic() + 30)
    return air_reading(city_name, coords, payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit-cities", type=int, choices=range(1, len(CITIES) + 1))
    args = parser.parse_args(argv)
    cities = list(CITIES)[:args.limit_cities]
    init_db()
    run = PipelineRun("fetch_daily", len(cities))
    if not OWM_API_KEY:
        run.record("air", missing=len(cities))
        run.error("OWM_API_KEY belum diset")
        return run.finish(failed=True)

    readings = []
    for i, city in enumerate(cities):
        if i:
            time.sleep(1)
        try:
            readings.append(fetch_city(city, **CITIES[city]))
            run.record("air", valid=1)
        except SOURCE_ERRORS as exc:
            run.record("air", missing=1, rejected=int(not isinstance(exc, requests.RequestException)))
            run.error(f"OWM {city}: {error_name(exc)}")

    if not readings:
        return run.finish(failed=True)
    with get_connection() as conn:
        for reading in readings:
            run.air_inserted += insert_reading(conn, reading)

    # Transaksi udara sudah commit. Batasi tahap cuaca untuk seluruh batch.
    deadline = time.monotonic() + 120
    hours = {r["city"]: r["timestamp_utc"] // 3600 * 3600 for r in readings}
    for city in cities:
        rows = checked_weather(run, city, CITIES[city], deadline, air_hour=hours.get(city))
        if not rows:
            continue
        with get_connection() as conn:
            run.weather_inserted += insert_weather(conn, rows)

    return run.finish()


if __name__ == "__main__":
    raise SystemExit(main())
