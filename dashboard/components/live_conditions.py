"""Ringkasan perubahan PM2.5 di dalam kartu kota."""
import pandas as pd


def sparkline(group):
    points = group.dropna(subset=["pm2_5"])
    if len(points) < 2:
        return '<div class="note">Tren belum tersedia</div>'
    values = points.pm2_5
    times = points.timestamp_utc
    x = 200 * (times - times.min()) / (times.max() - times.min())
    span = values.max() - values.min()
    y = 16 - 26 * (values - (values.min() + values.max()) / 2) / (span or 1)
    coords = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(x, y))
    delta = group.pm2_5.iloc[-1] - group.pm2_5.iloc[-2] if group.pm2_5.notna().tail(2).all() else None
    change = f"{delta:+.2f} µg/m³" if pd.notna(delta) else "N/A"
    return (f'<svg viewBox="0 0 200 32" preserveAspectRatio="none" aria-label="Tren PM2.5">'
            f'<polyline fill="none" stroke="var(--accent)" stroke-width="2" points="{coords}"/></svg>'
            f'<div class="note">Δ {change}</div>')
