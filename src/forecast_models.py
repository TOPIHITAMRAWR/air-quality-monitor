"""Prediksi PM2.5 dari prefix historis saja. Satu langkah = 3 jam UTC."""

import numpy as np
import pandas as pd

DAY = 8
STEP = pd.Timedelta(hours=3)
WEATHER = ["temperature_c", "humidity_pct", "wind_speed_ms",
           "precipitation_mm", "pressure_hpa"]


def load_city(conn, city):
    # Ambil jam UTC terbaru yang sudah tersedia saat pengukuran udara.
    # Backfill historis boleh terlambat. Revisi forecast harus sudah tersedia.
    frame = pd.read_sql_query(
        """SELECT a.timestamp_utc, a.pm2_5, w.temperature_c, w.humidity_pct,
                  w.wind_speed_ms, w.precipitation_mm, w.pressure_hpa
           FROM air_quality_readings a
           LEFT JOIN weather_observations w ON w.rowid = (
               SELECT b.rowid FROM weather_observations b
               WHERE b.city = a.city
                 AND b.timestamp_utc BETWEEN a.timestamp_utc - 10800
                                         AND (a.timestamp_utc / 3600) * 3600
                 AND (b.source = 'historical'
                      OR julianday(b.fetched_at) <= julianday(a.timestamp_utc, 'unixepoch'))
               ORDER BY b.timestamp_utc DESC, b.source = 'historical' DESC, b.source
               LIMIT 1
           )
           WHERE a.city=? AND a.pm2_5 >= 0 ORDER BY a.timestamp_utc""",
        conn, params=(city,),
    )
    frame.index = pd.to_datetime(frame.pop("timestamp_utc"), unit="s", utc=True)
    return frame.astype(float)


def naive(train, steps):
    return np.full(steps, train.pm2_5.iloc[-1])


def seasonal(train, steps):
    return np.resize(train.pm2_5.iloc[-DAY:].to_numpy(), steps)


def ets(train, steps):
    """ETS(A,N,N). Pilih alpha dengan SSE prediksi satu langkah pada train."""
    alpha = np.linspace(0.01, 1, 100)
    y = train.pm2_5.to_numpy()
    level = np.full_like(alpha, y[0])
    sse = np.zeros_like(level)
    for value in y[1:]:
        error = value - level
        sse += error ** 2
        level += alpha * error
    return np.full(steps, level[sse.argmin()])


def ridge(train, steps):
    """Ridge langsung per horizon. Fitur di origin t untuk target aktual t+h."""
    y = train.pm2_5
    features = train[WEATHER].copy()
    for column in WEATHER:
        features[f"{column}_lag1"] = train[column].shift(1)
    for lag in (0, 1, 2, DAY, DAY * 2):
        features[f"lag_{lag}"] = y.shift(lag)
    phase = 2 * np.pi * train.index.hour / 24
    features["sin"] = np.sin(phase)
    features["cos"] = np.cos(phase)
    x = features.to_numpy(dtype=float)
    result = []
    for h in range(1, steps + 1):
        # Jangan jadikan nilai hasil forward fill sebagai label.
        labels = train.actual.to_numpy()[h:]
        valid = np.isfinite(labels)
        a, b = x[:-h][valid], labels[valid]
        if not len(b):
            raise ValueError("Target Ridge kosong")
        mean = np.nansum(a, axis=0) / np.maximum(np.isfinite(a).sum(axis=0), 1)
        centered = np.nan_to_num(a - mean)
        scale = centered.std(axis=0)
        scale[scale == 0] = 1
        z = centered / scale
        weights = np.linalg.solve(z.T @ z + 10 * np.eye(z.shape[1]), z.T @ (b - b.mean()))
        result.append(b.mean() + (np.nan_to_num(x[-1] - mean) / scale) @ weights)
    return np.array(result)


MODELS = {"naive": naive, "seasonal_naive": seasonal, "ets": ets, "ridge": ridge}
