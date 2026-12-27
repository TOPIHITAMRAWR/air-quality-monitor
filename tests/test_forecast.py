"""Tes M2 dengan data sintetis. Tidak mengimpor Prophet."""

import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import database
import train_forecast as job
from forecast_models import DAY, STEP, WEATHER


def sample(days):
    index = pd.date_range("2026-07-01", periods=days * DAY + 1, freq=STEP, tz="UTC")
    frame = pd.DataFrame(20., columns=WEATHER, index=index)
    frame["pm2_5"] = np.arange(len(frame)) % DAY
    return frame


class ForecastTests(unittest.TestCase):
    def test_short_history(self):
        for frame in [sample(1).iloc[:0], sample(14).iloc[:-1]]:
            result = job.train_city("Jakarta", frame, True)
            self.assertEqual(result["status"], "insufficient_history")
            self.assertEqual(result["forecast"], [])

    def test_fallback_and_missing_weather(self):
        frame = sample(14)
        frame[WEATHER] = np.nan
        with patch.object(job, "prophet", side_effect=ImportError), self.assertLogs(level="ERROR"):
            result = job.train_city("Jakarta", frame, True)
        self.assertEqual(result["model"], "seasonal_naive")
        self.assertEqual(set(result["metrics"]), set(job.MODELS))
        self.assertEqual(len(result["forecast"]), DAY)
        self.assertEqual(result["forecast"][0]["timestamp_utc"],
                         int((frame.index[-1] + STEP).timestamp()))
        json.dumps(result, allow_nan=False)

    def test_holdout_does_not_change_validation_or_choice(self):
        frame = sample(21)
        before = job.train_city("Jakarta", frame)
        frame.iloc[-3 * DAY:] = 500.
        after = job.train_city("Jakarta", frame)
        self.assertEqual(before["model"], after["model"])
        for name in job.MODELS:
            self.assertEqual(before["metrics"][name]["validation"],
                             after["metrics"][name]["validation"])

    def test_no_future_weather_or_imputed_targets(self):
        frame = sample(21)
        frame.iloc[-DAY:, 0] = 900.
        frame = frame.drop(frame.index[-2])
        result = job.train_city("Jakarta", frame)
        frame.iloc[-DAY + 1:, 0] = 0.
        self.assertEqual(result["metrics"], job.train_city("Jakarta", frame)["metrics"])
        for score in result["metrics"].values():
            self.assertEqual(score["test"]["n"], 3 * DAY - 1)

    def test_mape(self):
        grid = sample(1)
        grid["actual"] = 0.
        model = lambda train, steps: np.ones(steps)
        score = job.evaluate(model, grid, [1])
        self.assertIsNone(score["mape"])
        self.assertEqual(score["mae"], 1)
        grid.iloc[-1, grid.columns.get_loc("actual")] = 2.
        score = job.evaluate(model, grid, [1])
        self.assertEqual((score["mape"], score["n_mape"]), (50, 1))

    def test_m1_utc_and_availability(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript(database.SCHEMA)
        conn.execute("""INSERT INTO pipeline_runs
            (run_id,pipeline,started_at,finished_at,status,validation_summary)
            VALUES ('1','fetch','a','b','partial','{}')""")
        self.assertEqual(job.latest_run(conn), ("fetch", "partial", "{}"))
        conn.execute("""INSERT INTO air_quality_readings
            (city,lat,lon,timestamp_utc,fetched_at,pm2_5)
            VALUES ('A',0,0,3700,'1970-01-01T01:01:40Z',0)""")
        conn.executemany("""INSERT INTO weather_observations
            (city,timestamp_utc,source,temperature_c,fetched_at)
            VALUES (?,3600,?,?,?)""", [
                ("B", "historical", 90, "1970-01-01T01:00:00Z"),
                ("A", "forecast", 25, "1970-01-01T01:00:00Z"),
                ("A", "historical", 30, "1970-01-01T01:02:00Z")])
        frame = job.load_city(conn, "A")
        self.assertEqual(frame.temperature_c.tolist(), [30])
        conn.execute("DELETE FROM weather_observations WHERE source='historical'")
        self.assertEqual(job.load_city(conn, "A").temperature_c.tolist(), [25])
        conn.execute("UPDATE weather_observations SET fetched_at='1970-01-01T01:02:00Z'")
        self.assertTrue(pd.isna(job.load_city(conn, "A").temperature_c.iloc[0]))
        self.assertEqual(frame.index[0], pd.Timestamp(3700, unit="s", tz="UTC"))
        self.assertEqual(job.train_city("B", job.load_city(conn, "B"))["status"],
                         "insufficient_history")
