"""Uji M1 tanpa API key atau akses ke database proyek."""

import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from email.utils import formatdate
from pathlib import Path
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import backfill_weather
import config
import database
import fetch_data
import weather
from clean import air_reading

HOUR = 1784678400  # 2026-07-22 00 UTC
AIR = {"list": [{"dt": HOUR + 3599, "main": {"aqi": 2}, "components": {
    "pm2_5": 15, "pm10": 20, "co": 200, "no2": 3, "o3": 2, "so2": 1,
}}]}


def payload(hours):
    return {
        "utc_offset_seconds": 0,
        "hourly_units": {
            "time": "unixtime", "temperature_2m": "°C", "relative_humidity_2m": "%",
            "wind_speed_10m": "m/s", "wind_direction_10m": "°",
            "precipitation": "mm", "surface_pressure": "hPa",
        },
        "hourly": {
            "time": [HOUR + 3600 * i for i in range(hours)],
            "temperature_2m": [30] * hours, "relative_humidity_2m": [70] * hours,
            "wind_speed_10m": [2] * hours, "wind_direction_10m": [190] * hours,
            "precipitation": [0] * hours, "surface_pressure": [1008] * hours,
        },
    }


def response(data):
    result = Mock()
    result.json.return_value = data
    return result


def limited(value=None):
    result = requests.Response()
    result.status_code = 429
    if value is not None:
        result.headers["Retry-After"] = value
    return result


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.enterContext(patch.object(database, "DB_PATH", str(self.path)))
        self.enterContext(patch.object(fetch_data, "OWM_API_KEY", "dummy-secret"))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.enterContext(patch("time.time", return_value=HOUR + 86400))
        self.get = self.enterContext(patch("requests.get"))

    def query(self, sql):
        with database.get_connection() as conn:
            return conn.execute(sql).fetchall()

    def summary(self):
        return json.loads(self.query("SELECT validation_summary FROM pipeline_runs "
                                     "ORDER BY rowid DESC LIMIT 1")[0][0])

    def test_retry_after_seconds_and_date(self):
        date = formatdate(HOUR + 86403, usegmt=True)
        self.get.side_effect = [limited("2"), response(AIR), limited(date), response(payload(25))]
        self.assertEqual(fetch_data.main(["--limit-cities", "1"]), 0)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [2, 3])
        self.assertEqual(self.summary()["weather"], dict(valid=25, missing=0, rejected=0))

    def test_429_exhausted_weather_preserves_air(self):
        self.get.side_effect = [response(AIR), limited("bad"), limited(), limited()]
        with patch("random.uniform", return_value=0.1):
            self.assertEqual(fetch_data.main(["--limit-cities", "1"]), 0)
        self.assertEqual(self.get.call_count, 4)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [0.6, 1.1])
        row, = self.query("SELECT status, air_inserted, error_summary FROM pipeline_runs")
        self.assertEqual(row[:2], ("partial", 1))
        self.assertIn("HTTP 429", row[2])
        self.assertEqual(self.summary()["weather"]["missing"], 25)

    def test_429_owm_continues_next_city(self):
        self.get.side_effect = [limited("0")] * 3 + [response(AIR), response(payload(25)),
                                                     response(payload(25))]
        self.assertEqual(fetch_data.main(["--limit-cities", "2"]), 0)
        self.assertEqual(self.query("SELECT city FROM air_quality_readings"), [("Surabaya",)])
        self.assertEqual(self.summary()["air"], dict(valid=1, missing=1, rejected=0))

    def test_long_retry_after_respects_deadline(self):
        self.get.return_value = limited("9999")
        with self.assertRaises(requests.HTTPError):
            fetch_data.fetch_city("Jakarta", **config.CITIES["Jakarta"])
        self.sleep.assert_not_called()
        self.assertEqual(self.get.call_count, 1)

    def test_invalid_owm_timestamp(self):
        for value in (None, "", "1784678400", True, 1, HOUR * 1000, HOUR - 1, HOUR + 90000):
            with self.subTest(value=value), self.assertRaises(ValueError):
                air_reading("Jakarta", config.CITIES["Jakarta"],
                            {"list": [dict(AIR["list"][0], dt=value)]})

    def test_malformed_weather_logged(self):
        for key, values in [("time", None), ("time", []), ("time", [None, HOUR]),
                            ("time", [HOUR, HOUR]), ("wind_speed_10m", [1])]:
            data = payload(2)
            data["hourly"][key] = values
            self.get.side_effect = [response(AIR), response(data)]
            self.assertEqual(fetch_data.main(["--limit-cities", "1"]), 0)
            self.assertEqual(self.summary()["weather"], dict(valid=0, missing=25, rejected=2))
        self.assertEqual(self.query("SELECT count(*) FROM weather_observations"), [(0,)])

    def test_gap_and_shifted_weather(self):
        for omitted in (0, 12):
            data = payload(26)
            for values in data["hourly"].values():
                values.pop(omitted)
            self.get.side_effect = [response(AIR), response(data)]
            self.assertEqual(fetch_data.main(["--limit-cities", "1"]), 0)
            self.assertEqual(self.summary()["weather"], dict(valid=24, missing=1, rejected=1))
            status, error = self.query("SELECT status, error_summary FROM pipeline_runs "
                                       "ORDER BY rowid DESC LIMIT 1")[0]
            self.assertEqual(status, "partial")
            self.assertEqual("jam OWM hilang" in error, omitted == 0)

    def test_upgrade_log_preserves_runs(self):
        database.init_db()
        with database.get_connection() as conn:
            conn.execute("ALTER TABLE pipeline_runs DROP COLUMN validation_summary")
            conn.execute("INSERT INTO pipeline_runs(run_id,pipeline,started_at,status) "
                         "VALUES ('old','fetch_daily','2026-07-22','success')")
        database.init_db()
        self.assertEqual(self.query("SELECT run_id,validation_summary FROM pipeline_runs"),
                         [("old", None)])

    def test_registry(self):
        self.assertEqual(len(config.CITIES), 18)
        legacy = {c["city"]: (c["lat"], c["lon"]) for c in config.CITY_REGISTRY if c["legacy"]}
        self.assertEqual(legacy, {
            "Jakarta": (-6.2088, 106.8456), "Surabaya": (-7.2575, 112.7521),
            "Bandung": (-6.9175, 107.6191), "Medan": (3.5952, 98.6722),
            "Makassar": (-5.1477, 119.4327),
        })

    def test_migration_preserves_data_and_join(self):
        with database.get_connection() as conn:
            conn.executescript(database.SCHEMA.split("CREATE TABLE IF NOT EXISTS weather")[0])
            reading = air_reading("Jakarta", config.CITIES["Jakarta"], AIR)
            database.insert_reading(conn, reading)
        old = self.query("SELECT * FROM air_quality_readings")
        database.init_db()
        database.init_db()
        backup, = self.path.parent.glob("*.bak")
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute("SELECT * FROM air_quality_readings").fetchall(), old)
        self.assertEqual(len(old[0]), 13)
        self.assertEqual(self.query("SELECT weather_source FROM air_quality_weather"), [(None,)])
        with database.get_connection() as conn:
            self.assertEqual(database.insert_reading(conn, reading), 0)
            for source in ("forecast", "historical"):
                rows = weather.parse_hourly("Jakarta", payload(2), source)
                self.assertEqual(database.insert_weather(conn, rows), 2)
                self.assertEqual(database.insert_weather(conn, rows), 0)
        self.assertEqual(self.query("SELECT * FROM air_quality_readings"), old)
        self.assertEqual(self.query("SELECT weather_timestamp_utc, weather_source "
                                    "FROM air_quality_weather"), [(HOUR, "historical")])

    def test_timeout_after_air_commit(self):
        def get(url, params, timeout):
            if url == config.OWM_BASE_URL:
                return response(AIR)
            self.assertEqual(self.query("SELECT count(*) FROM air_quality_readings"), [(2,)])
            self.assertLessEqual(timeout, 8)
            self.assertEqual(params["timezone"], "UTC")
            self.assertEqual(params["timeformat"], "unixtime")
            self.assertEqual(params["wind_speed_unit"], "ms")
            raise requests.Timeout("dummy-secret")
        self.get.side_effect = get
        self.assertEqual(fetch_data.main(["--limit-cities", "2"]), 0)
        self.assertEqual(self.get.call_count, 6)
        row, = self.query("SELECT status, cities_total, air_inserted, weather_inserted, "
                          "errors_count, error_summary FROM pipeline_runs")
        self.assertEqual(row[:5], ("partial", 2, 2, 0, 2))
        self.assertIn("Open-Meteo Jakarta: Timeout", row[5])
        self.assertNotIn("dummy-secret", row[5])

    def test_all_owm_failed(self):
        self.get.side_effect = requests.HTTPError("dummy-secret")
        self.assertEqual(fetch_data.main(["--limit-cities", "2"]), 3)
        row, = self.query("SELECT status, errors_count, error_summary FROM pipeline_runs")
        self.assertEqual(row[:2], ("failed", 2))
        self.assertNotIn("dummy-secret", row[2])

    def test_invalid_response_does_not_block_next_city(self):
        self.get.side_effect = [response({}), response(AIR), response(None), response(payload(25))]
        self.assertEqual(fetch_data.main(["--limit-cities", "2"]), 0)
        self.assertEqual(self.query("SELECT status, air_inserted, weather_inserted, errors_count "
                                    "FROM pipeline_runs"), [("partial", 1, 25, 2)])

    def test_repeat_fetch_counts_only_inserts(self):
        self.get.side_effect = [response(AIR), response(payload(25))] * 2
        for _ in range(2):
            self.assertEqual(fetch_data.main(["--limit-cities", "1"]), 0)
        self.assertEqual(self.query("SELECT status, air_inserted, weather_inserted "
                                    "FROM pipeline_runs ORDER BY rowid"),
                         [("success", 1, 25), ("success", 0, 0)])

    def test_expired_weather_budget_skips_request(self):
        with self.assertRaises(requests.Timeout):
            weather.fetch_weather("Jakarta", config.CITIES["Jakarta"], deadline=0)
        self.get.assert_not_called()

    def test_invalid_weather(self):
        for section, key, value in [
            ("hourly", "time", [HOUR, HOUR]), ("hourly", "wind_speed_10m", [1]),
            ("hourly", "relative_humidity_2m", [50, 101]), ("hourly_units", "wind_speed_10m", "km/h"),
        ]:
            data = payload(2)
            data[section][key] = value
            with self.assertRaises(ValueError):
                weather.parse_hourly("Jakarta", data, "forecast")
        data = payload(2)
        data["utc_offset_seconds"] = 25200
        with self.assertRaises(ValueError):
            weather.parse_hourly("Jakarta", data, "forecast")

    def test_backfill_resumes_only_missing_legacy_hours(self):
        data = payload(24)
        data["hourly"]["temperature_2m"][0] = None
        self.get.side_effect = [response(data)] + [response(payload(24)) for _ in range(5)]
        with patch.object(backfill_weather, "datetime", wraps=datetime) as dt:
            dt.now.return_value = datetime(2026, 7, 22, 3, 15, tzinfo=timezone.utc)
            for _ in range(3):
                self.assertEqual(backfill_weather.main(), 0)
        self.assertEqual(self.get.call_count, 6)
        self.assertEqual(self.query("SELECT status, weather_inserted FROM pipeline_runs ORDER BY rowid"),
                         [("partial", 19), ("success", 1), ("success", 0)])
        self.assertEqual(self.query("SELECT count(*) FROM air_quality_readings"), [(0,)])
        cities = {r[0] for r in self.query("SELECT DISTINCT city FROM weather_observations")}
        self.assertEqual(cities, {"Jakarta", "Surabaya", "Bandung", "Medan", "Makassar"})

    def test_chunk_boundary_utc(self):
        database.init_db()
        now = datetime(2026, 8, 22, 0, 15, tzinfo=timezone.utc)
        first, last = backfill_weather.pending_chunks("Jakarta", now)
        self.assertEqual(len(first[2]), 31 * 24)
        self.assertEqual(max(first[2]) + 3600, min(last[2]))
        self.assertEqual(last[2], {HOUR + 31 * 86400})


if __name__ == "__main__":
    unittest.main()
