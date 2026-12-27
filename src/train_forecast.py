"""Backtest rolling origin dan ekspor prediksi PM2.5 tanpa menulis SQLite."""

import argparse
import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from config import CITIES, DB_PATH, ROOT
from forecast_models import DAY, MODELS, STEP, WEATHER, load_city
from forecast import evaluate, predict, prophet


def latest_run(conn):
    # Database sebelum migrasi M1 belum memiliki validation_summary.
    columns = {r[1] for r in conn.execute("PRAGMA table_info(pipeline_runs)")}
    summary = "validation_summary" if "validation_summary" in columns else "NULL"
    return conn.execute(
        f"""SELECT pipeline, status, {summary} FROM pipeline_runs
            WHERE finished_at IS NOT NULL ORDER BY finished_at DESC LIMIT 1"""
    ).fetchone()


def train_city(city, frame, use_prophet=False):
    result = {"city": city, "status": "insufficient_history", "metrics": {}, "forecast": []}
    if (frame.empty or frame.index[-1] - frame.index[0] < pd.Timedelta(days=14)
            or frame.index.normalize().nunique() < 14):
        return result

    # Label waktu = batas akhir interval. Forward fill hanya dari masa lalu.
    grid = frame.resample(STEP, origin="end", closed="right", label="right").last()
    grid["actual"] = grid.pm2_5
    grid["pm2_5"] = grid.pm2_5.ffill()
    result["weather_bins"] = int(grid[WEATHER].notna().any(axis=1).sum())
    # Sisakan minimal 7 hari awal. Maksimal 7 origin validasi dan 3 uji.
    origins = [i for i in range(len(grid) - DAY, DAY * 7 - 1, -DAY)
               if grid.actual.iloc[i:i + DAY].notna().any()][:10][::-1]
    if len(origins) < 2:
        return result
    split = min(3, len(origins) // 2)
    validation, test = origins[:-split], origins[-split:]
    models = MODELS.copy()
    if use_prophet:
        models["prophet"] = prophet
    for name, model in models.items():
        try:
            valid = evaluate(model, grid, validation)
            score = evaluate(model, grid, test)
            result["metrics"][name] = {"validation": valid, "test": score}
        except Exception:
            if name != "prophet":
                raise
            logging.exception("%s: Prophet dilewati", city)

    ranking = sorted(result["metrics"], key=lambda k: result["metrics"][k]["validation"]["mae"])
    for name in ranking:
        try:
            values = predict(models[name], grid)
            break
        except Exception:
            if name != "prophet":
                raise
            logging.exception("%s: refit Prophet gagal, gunakan model berikutnya", city)

    origin = grid.index[-1]
    result.update(status="ok", model=name, origin_utc=int(origin.timestamp()),
                  forecast=[{"timestamp_utc": int((origin + h * STEP).timestamp()),
                             "pm2_5": float(value)}
                            for h, value in enumerate(values, 1)])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", choices=CITIES)
    parser.add_argument("--prophet", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "artifacts")
    args = parser.parse_args()
    cities = [args.city] if args.city else CITIES
    args.output.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(Path(DB_PATH).as_uri() + "?mode=ro", uri=True)) as conn:
        print("Pipeline M1 terakhir (pipeline, status, validation_summary):", latest_run(conn))
        for city in cities:
            result = train_city(city, load_city(conn, city), args.prophet)
            path = args.output / f"{city}.json"
            content = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            path.write_text(content + "\n", encoding="utf-8")
            print(city, result["status"], result.get("model"), result["metrics"])


if __name__ == "__main__":
    main()
