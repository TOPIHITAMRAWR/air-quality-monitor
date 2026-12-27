"""Evaluasi rolling origin dan kandidat Prophet opsional untuk job M2."""

import numpy as np
import pandas as pd

from forecast_models import DAY, STEP


def predict(model, train):
    values = np.asarray(model(train, DAY), dtype=float)
    if values.shape != (DAY,) or not np.isfinite(values).all():
        raise ValueError("Prediksi tidak valid")
    return values.clip(min=0)


def evaluate(model, grid, origins):
    errors = []
    percentages = []
    for i in origins:
        actual = grid.actual.iloc[i:i + DAY].to_numpy()
        observed = np.isfinite(actual)
        if observed.any():
            forecast = predict(model, grid.iloc[:i])
            delta = forecast - actual
            errors.extend(delta[observed])
            nonzero = observed & (actual != 0)
            percentages.extend(np.abs(delta[nonzero] / actual[nonzero]))
    if not errors:
        raise ValueError("Tidak ada target aktual")
    return {"mae": float(np.mean(np.abs(errors))),
            "mape": float(100 * np.mean(percentages)) if percentages else None,
            "n_mape": len(percentages),
            "rmse": float(np.sqrt(np.mean(np.square(errors)))), "n": len(errors)}


def prophet(train, steps):
    from prophet import Prophet

    history = pd.DataFrame({"ds": train.index.tz_localize(None), "y": train.actual.to_numpy()})
    model = Prophet(daily_seasonality=True, weekly_seasonality=True,
                    yearly_seasonality=False, uncertainty_samples=0)
    model.fit(history.dropna())
    future = pd.DataFrame({"ds": pd.date_range(history.ds.iloc[-1] + STEP,
                                               periods=steps, freq=STEP)})
    return model.predict(future).yhat.to_numpy()
