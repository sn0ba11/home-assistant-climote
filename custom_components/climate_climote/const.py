"""Constants for the Climote integration."""

from __future__ import annotations

DOMAIN = "climate_climote"

MANUFACTURER = "Climote"
MODEL = "Remote Heating Controller"
HUB_NAME = "Climote Hub"

# Config entry data keys (credentials only).
CONF_CLIMOTE_ID = "climote_id"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"

# Config entry option keys.
CONF_REFRESH_INTERVAL = "interval"  # hours between device polls
CONF_BOOST_DURATION = "boost"  # default boost duration in hours (string)

DEFAULT_REFRESH_INTERVAL = 24
DEFAULT_BOOST_DURATION = "0.5"

# Boost durations accepted by the Climote web interface, in hours.
VALID_BOOST_VALUES = [
    "0.5",
    "1.0",
    "2.0",
    "3.0",
    "4.0",
    "5.0",
    "6.0",
    "7.0",
    "8.0",
    "9.0",
]


def sanitized_device_id(device_id: str) -> str:
    """Return a redacted form of the Climote device id, safe for names/logs."""
    return f"******{device_id[-4:]}"
