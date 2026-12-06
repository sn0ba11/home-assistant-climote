"""Small helpers for the Climote integration."""

from __future__ import annotations

from datetime import datetime

MINUTES_PER_DAY = 24 * 60


def clock_offset_minutes(earlier: str | None, later: str | None) -> int | None:
    """Minutes from `earlier` to `later` on a 24-hour "HH:MM" clock.

    Handles midnight rollover: 23:58 -> 00:03 is 5 minutes. Differences of
    more than 12 hours are interpreted as the clock running backwards
    (negative offset) rather than a huge forward jump.
    """
    try:
        earlier_time = datetime.strptime(earlier, "%H:%M")
        later_time = datetime.strptime(later, "%H:%M")
    except (TypeError, ValueError):
        return None

    diff = int((later_time - earlier_time).total_seconds() // 60) % MINUTES_PER_DAY
    if diff > MINUTES_PER_DAY // 2:
        diff -= MINUTES_PER_DAY
    return diff
