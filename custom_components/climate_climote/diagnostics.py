"""Diagnostics support for the Climote integration."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from . import ClimoteRuntimeData
from .const import CONF_CLIMOTE_ID, CONF_PASSWORD, CONF_USERNAME, DOMAIN

TO_REDACT = {CONF_CLIMOTE_ID, CONF_USERNAME, CONF_PASSWORD, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    runtime: ClimoteRuntimeData = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime.coordinator
    data = coordinator.data

    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "zones": {
            str(zone_id): asdict(zone) for zone_id, zone in data.zones.items()
        }
        if data is not None
        else None,
        "updated_at": data.updated_at if data else None,
        "unit_time": data.unit_time if data else None,
        "fetched_at": data.fetched_at.isoformat() if data else None,
        "last_update_success": coordinator.last_update_success,
        "boost_durations": {
            str(zone_id): hours
            for zone_id, hours in runtime.boost_durations.items()
        },
    }
