"""The Climote integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import ClimoteClient, ClimoteStatus, ClimoteZoneStatus
from .const import (
    CONF_BOOST_DURATION,
    CONF_CLIMOTE_ID,
    CONF_PASSWORD,
    CONF_REFRESH_INTERVAL,
    CONF_USERNAME,
    DEFAULT_BOOST_DURATION,
    DEFAULT_REFRESH_INTERVAL,
    DOMAIN,
)
from .coordinator import ClimoteDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.SELECT,
    Platform.SENSOR,
]


@dataclass
class ClimoteRuntimeData:
    """Runtime objects stored under hass.data[DOMAIN][entry_id]."""

    client: ClimoteClient
    coordinator: ClimoteDataUpdateCoordinator
    # Per-zone boost duration (hours) chosen via the select entities.
    boost_durations: dict[int, float] = field(default_factory=dict)

    def boost_hours_for(self, zone_id: int) -> float:
        """Return the boost duration to use for a zone."""
        default = self.coordinator.config_entry.options.get(
            CONF_BOOST_DURATION, DEFAULT_BOOST_DURATION
        )
        return self.boost_durations.get(zone_id, float(default))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Climote from a config entry."""
    # Each entry gets its own session: the Climote login is cookie based and
    # a shared cookie jar would mix sessions between accounts.
    session = async_create_clientsession(hass)
    client = ClimoteClient(
        session,
        entry.data[CONF_CLIMOTE_ID],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )

    # Do not hold Home Assistant startup hostage to Climote's slow service.
    # Status/auth failures are handled by coordinator refreshes after entities
    # have been restored.
    # Fixed three-zone hub layout. Cached status refreshes update values, not
    # zone labels or which entities exist. See the limitation in README.md.
    client.zone_names = {1: "Living", 2: "Zone 2", 3: "Water"}
    coordinator = ClimoteDataUpdateCoordinator(hass, entry, client)
    # Seed the coordinator so all platforms can be created immediately.
    # The background physical refresh below replaces this placeholder.
    coordinator.async_set_updated_data(
        ClimoteStatus(
            zones={
                zone_id: ClimoteZoneStatus(
                    zone_id=zone_id,
                    name=zone_name,
                    current_temperature=None,
                    target_temperature=None,
                    boosted=False,
                    burner_on=False,
                    boost_minutes_remaining=None,
                )
                for zone_id, zone_name in client.zone_names.items()
            },
            updated_at=None,
            unit_time=None,
            fetched_at=datetime.now(UTC),
        )
    )

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = ClimoteRuntimeData(
        client=client, coordinator=coordinator
    )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Prime entities from Climote's cached server state first.  Starting a
    # physical refresh here grabs the client's lock for up to 135 seconds and
    # leaves Home Assistant showing the placeholder OFF state meanwhile.
    hass.async_create_task(
        coordinator.async_request_refresh(), "climote cached status refresh"
    )
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        runtime: ClimoteRuntimeData = hass.data[DOMAIN].pop(entry.entry_id)
        await runtime.client.async_close()
    return unload_ok


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old config entries."""
    if entry.version > 2:
        # Downgrade from a future version is not supported.
        return False

    if entry.version == 1:
        # v1 stored everything (credentials, options, test mode) in data.
        data = {
            key: value
            for key, value in entry.data.items()
            if key in (CONF_CLIMOTE_ID, CONF_USERNAME, CONF_PASSWORD)
        }
        options = {
            CONF_REFRESH_INTERVAL: entry.data.get(
                CONF_REFRESH_INTERVAL, DEFAULT_REFRESH_INTERVAL
            ),
            CONF_BOOST_DURATION: str(
                entry.data.get(CONF_BOOST_DURATION, DEFAULT_BOOST_DURATION)
            ),
        }
        hass.config_entries.async_update_entry(
            entry, data=data, options=options, version=2
        )
        _LOGGER.debug("Migrated config entry from version 1 to 2")

    return True
