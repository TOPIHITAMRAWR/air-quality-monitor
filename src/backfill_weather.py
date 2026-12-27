"""Isi arsip per jam untuk kota lama saja. Jalankan ulang untuk melengkapi celah."""

import time
from datetime import date, datetime, timedelta, timezone

from config import CITIES, CITY_REGISTRY
from database import PipelineRun, get_connection, init_db, insert_weather
from weather import checked_weather

START = date(2026, 7, 22)


def missing_hours(city, first, stop):
    with get_connection() as conn:
        existing = conn.execute(
            """SELECT timestamp_utc FROM weather_observations
               WHERE city=? AND source='historical' AND timestamp_utc>=? AND timestamp_utc<?""",
            (city, first, stop),
        )
        return set(range(first, stop, 3600)).difference(ts for ts, in existing)


def pending_chunks(city, now):
    # Akhir eksklusif, abaikan jam mendatang meskipun API memberi satu hari penuh.
    cutoff = (int(now.timestamp()) // 3600 + 1) * 3600
    start = START
    while start <= now.date():
        end = min(start + timedelta(days=30), now.date())
        first = int(datetime.combine(start, datetime.min.time(), timezone.utc).timestamp())
        stop = min(cutoff, first + ((end - start).days + 1) * 86400)
        missing = missing_hours(city, first, stop)
        if missing:
            yield start, end, missing
        start = end + timedelta(days=1)


def main():
    init_db()
    cities = [row["city"] for row in CITY_REGISTRY if row["legacy"]]
    run = PipelineRun("backfill_weather", len(cities))
    now = datetime.now(timezone.utc)
    deadline = time.monotonic() + 600
    received = False
    for city in cities:
        for start, end, missing in pending_chunks(city, now):
            label = f"Open-Meteo Historical {city} {start} s/d {end}"
            if time.monotonic() >= deadline:
                run.record("weather", missing=len(missing))
                run.error(f"{label}: batas waktu backfill, lanjutkan pada run berikutnya")
                return run.finish(failed=not received)
            rows = checked_weather(run, city, CITIES[city], deadline, start=start, end=end,
                                   missing=missing)
            if not rows:
                continue
            received = True
            with get_connection() as conn:
                inserted = insert_weather(conn, rows)
            run.weather_inserted += inserted
            print(f"{label}: +{inserted}")

    return run.finish(failed=bool(run.errors) and not received)


if __name__ == "__main__":
    raise SystemExit(main())
