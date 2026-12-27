"""GET dengan batas percobaan dan waktu tunggu untuk kedua sumber."""

import random
import time
from email.utils import parsedate_to_datetime

import requests

MAX_ATTEMPTS = 3


def retry_after(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is not None:
            return max(0, when.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return None


def get_json(url, params, timeout, deadline):
    for attempt in range(MAX_ATTEMPTS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise requests.Timeout()
        try:
            response = requests.get(url, params=params, timeout=min(timeout, remaining))
            response.raise_for_status()
        except requests.RequestException as exc:
            status = exc.response.status_code if exc.response is not None else None
            delay = None
            if status == 429:
                if attempt + 1 >= MAX_ATTEMPTS:
                    raise
                delay = retry_after(exc.response.headers.get("Retry-After"))
            elif attempt or not (isinstance(exc, (requests.Timeout, requests.ConnectionError))
                                 or (status is not None and status >= 500)):
                raise
            if delay is None:
                delay = 0.5 * 2**attempt + random.uniform(0, 0.25)
            # Jangan ulang lebih awal jika Retry-After melampaui anggaran.
            if delay >= deadline - time.monotonic():
                raise
            time.sleep(delay)
        else:
            return response.json()


def error_name(exc):
    # URL pada pesan exception bisa mengandung appid.
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"HTTP {exc.response.status_code}"
    return type(exc).__name__
