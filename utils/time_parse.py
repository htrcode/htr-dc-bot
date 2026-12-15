"""Small helper to parse human-friendly durations like '10m', '2h30m', '1d'."""
from __future__ import annotations

import re
from datetime import timedelta

_UNIT_SECONDS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
    "w": 604800,
}

_PATTERN = re.compile(r"(\d+)\s*([smhdw])", re.IGNORECASE)


class DurationError(ValueError):
    pass


def parse_duration(text: str) -> timedelta:
    """Parses strings like '30s', '10m', '2h', '1d', '1w', or combos
    like '1h30m'. Raises DurationError on anything unparseable."""
    text = text.strip().lower()
    if not text:
        raise DurationError("Duration cannot be empty.")

    matches = _PATTERN.findall(text)
    if not matches:
        raise DurationError(
            "Couldn't understand that duration. Use formats like `10m`, "
            "`2h`, `1d`, or `1h30m`."
        )

    # Make sure the whole string was consumed by valid tokens (catches
    # typos like "10mins" silently being read as "10m").
    rebuilt = "".join(f"{n}{u}" for n, u in matches)
    if rebuilt != text.replace(" ", ""):
        raise DurationError(
            "Couldn't understand that duration. Use formats like `10m`, "
            "`2h`, `1d`, or `1h30m`."
        )

    total_seconds = 0
    for amount, unit in matches:
        total_seconds += int(amount) * _UNIT_SECONDS[unit]

    if total_seconds <= 0:
        raise DurationError("Duration must be greater than 0.")

    # Discord timeouts cap at 28 days.
    if total_seconds > 28 * 86400:
        raise DurationError("Timeout duration can't exceed 28 days.")

    return timedelta(seconds=total_seconds)
