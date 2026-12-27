"""
Skema dan fungsi database SQLite.

Kenapa SQLite: gratis, tanpa server, cukup untuk skala data proyek ini
(ribuan-puluhan ribu baris selama beberapa bulan fetch berkala).
"""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from config import DB_PATH


SCHEMA = """
CREATE TABLE IF NOT EXISTS air_quality_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    city TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    timestamp_utc INTEGER NOT NULL,   -- unix timestamp dari API (dt field)
    fetched_at TEXT NOT NULL,          -- kapan baris ini di-insert (ISO string)
    aqi INTEGER,                       -- 1-5 sesuai skala OpenWeatherMap
    pm2_5 REAL,
    pm10 REAL,
    co REAL,
    no2 REAL,
    o3 REAL,
    so2 REAL,
    UNIQUE(city, timestamp_utc)        -- cegah duplikat kalau cron jalan dobel
);

CREATE INDEX IF NOT EXISTS idx_city_timestamp
    ON air_quality_readings (city, timestamp_utc);

CREATE TABLE IF NOT EXISTS weather_observations (
    city TEXT NOT NULL,
    timestamp_utc INTEGER NOT NULL,
    temperature_c REAL,
    humidity_pct REAL,
    wind_speed_ms REAL,
    wind_direction_deg REAL,
    precipitation_mm REAL,
    pressure_hpa REAL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (city, timestamp_utc, source)
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    pipeline TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running','success','partial','failed')),
    cities_total INTEGER NOT NULL DEFAULT 0,
    air_inserted INTEGER NOT NULL DEFAULT 0,
    weather_inserted INTEGER NOT NULL DEFAULT 0,
    errors_count INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT,
    validation_summary TEXT
);

CREATE INDEX IF NOT EXISTS idx_pipeline_started
    ON pipeline_runs(pipeline, started_at);

-- Pertahankan detik pengukuran OWM. Pilih satu sumber untuk awal jam UTC.
CREATE VIEW IF NOT EXISTS air_quality_weather AS
SELECT a.*, w.timestamp_utc AS weather_timestamp_utc, w.source AS weather_source,
       w.temperature_c, w.humidity_pct, w.wind_speed_ms, w.wind_direction_deg,
       w.precipitation_mm, w.pressure_hpa
FROM air_quality_readings AS a
LEFT JOIN weather_observations AS w
  ON w.city = a.city AND w.timestamp_utc = (a.timestamp_utc / 3600) * 3600
 AND w.source = (
    SELECT source FROM weather_observations
    WHERE city = a.city AND timestamp_utc = (a.timestamp_utc / 3600) * 3600
    ORDER BY source = 'historical' DESC, source LIMIT 1
 );
"""


@contextmanager
def get_connection():
    """Context manager supaya koneksi selalu ditutup meski ada error."""
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Backup satu kali sebelum migrasi database lama."""
    with get_connection() as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "air_quality_readings" in tables and "weather_observations" not in tables:
            backup = Path(f"{DB_PATH}.{uuid4().hex}.bak")
            with closing(sqlite3.connect(backup)) as dest:
                conn.backup(dest)
            print(f"Backup SQLite: {backup}")
        conn.executescript("BEGIN;\n" + SCHEMA)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(pipeline_runs)")}
        if "validation_summary" not in columns:
            conn.execute("ALTER TABLE pipeline_runs ADD COLUMN validation_summary TEXT")


def insert_reading(conn, reading: dict):
    """
    Insert satu baris data. Pakai INSERT OR IGNORE supaya duplikat
    (city + timestamp_utc sama) tidak menyebabkan error, cukup di-skip.
    """
    return conn.execute(
        """
        INSERT OR IGNORE INTO air_quality_readings
            (city, lat, lon, timestamp_utc, fetched_at,
             aqi, pm2_5, pm10, co, no2, o3, so2)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            reading["city"],
            reading["lat"],
            reading["lon"],
            reading["timestamp_utc"],
            reading["fetched_at"],
            reading["aqi"],
            reading["pm2_5"],
            reading["pm10"],
            reading["co"],
            reading["no2"],
            reading["o3"],
            reading["so2"],
        ),
    ).rowcount


def insert_weather(conn, rows):
    return conn.executemany(
        """INSERT INTO weather_observations
           (city, timestamp_utc, temperature_c, humidity_pct, wind_speed_ms,
            wind_direction_deg, precipitation_mm, pressure_hpa, source, fetched_at)
           VALUES (:city, :timestamp_utc, :temperature_c, :humidity_pct, :wind_speed_ms,
                   :wind_direction_deg, :precipitation_mm, :pressure_hpa, :source, :fetched_at)
           ON CONFLICT(city, timestamp_utc, source) DO NOTHING""",
        rows,
    ).rowcount


class PipelineRun:
    """Simpan status terpisah dari transaksi data masing-masing sumber."""

    def __init__(self, pipeline, cities_total):
        self.run_id = uuid4().hex
        self.air_inserted = self.weather_inserted = 0
        self.errors = []
        self.validation = {}
        self.started = datetime.now(timezone.utc)
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO pipeline_runs
                   (run_id, pipeline, cities_total, started_at, status)
                   VALUES (?, ?, ?, ?, 'running')""",
                (self.run_id, pipeline, cities_total, self.started.isoformat()),
            )

    def record(self, source, valid=0, missing=0, rejected=0):
        counts = self.validation.setdefault(source, {"valid": 0, "missing": 0, "rejected": 0})
        counts["valid"] += valid
        counts["missing"] += missing
        counts["rejected"] += rejected

    def error(self, message):
        self.errors.append(message)
        print(f"[GAGAL] {message}")

    def finish(self, failed=False):
        status = "failed" if failed else "partial" if self.errors else "success"
        finished = datetime.now(timezone.utc)
        with get_connection() as conn:
            conn.execute(
                """UPDATE pipeline_runs SET finished_at=?, status=?, air_inserted=?,
                   weather_inserted=?, errors_count=?, error_summary=?, validation_summary=?
                   WHERE run_id=?""",
                (finished.isoformat(), status, self.air_inserted, self.weather_inserted,
                 len(self.errors), "\n".join(self.errors) or None, json.dumps(self.validation),
                 self.run_id),
            )
        print(f"{status}: udara +{self.air_inserted}, cuaca +{self.weather_inserted}, "
              f"error {len(self.errors)}, durasi {finished - self.started}")
        return 3 if failed else 0


def count_readings():
    """Berguna untuk cek cepat: sudah berapa banyak data terkumpul."""
    with get_connection() as conn:
        cur = conn.execute("SELECT COUNT(*) FROM air_quality_readings")
        return cur.fetchone()[0]


if __name__ == "__main__":
    init_db()
    print(f"Database siap di: {DB_PATH}")
    print(f"Jumlah baris saat ini: {count_readings()}")
