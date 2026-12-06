"""Boost time remaining sensors for the Climote integration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from . import ClimoteRuntimeData
from .const import DOMAIN
from .entity import ClimoteZoneEntity
from .util import clock_offset_minutes


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up boost remaining sensors for every zone."""
    runtime: ClimoteRuntimeData = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        ClimoteBoostRemainingSensor(runtime, zone_id)
        for zone_id in runtime.coordinator.data.zones
    )


class ClimoteBoostRemainingSensor(ClimoteZoneEntity, SensorEntity):
    """Minutes of boost remaining for a zone.

    The device reports the remaining minutes as of its own clock; the value
    shown is corrected for the device-to-server clock offset (midnight
    rollover safe) and for how long ago the data was fetched, then counted
    down locally once a minute between polls.
    """

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_icon = "mdi:clock"
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, runtime: ClimoteRuntimeData, zone_id: int) -> None:
        """Initialise the sensor."""
        super().__init__(runtime, zone_id, "sensor")
        self._attr_name = f"{self.zone_name} Boost remaining"

    async def async_added_to_hass(self) -> None:
        """Recompute the countdown once a minute between coordinator polls."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._async_tick, timedelta(minutes=1)
            )
        )

    async def _async_tick(self, _now: datetime) -> None:
        if self.zone is not None and self.zone.boost_minutes_remaining is not None:
            self.async_write_ha_state()

    @property
    def native_value(self) -> int | None:
        """Return the corrected minutes remaining, or None when not boosting."""
        data = self.coordinator.data
        zone = self.zone
        if data is None or zone is None or zone.boost_minutes_remaining is None:
            return None

        # Lag between the device generating the data (unit_time) and the
        # service receiving it (updated_at); handles midnight rollover.
        unit_offset = clock_offset_minutes(data.unit_time, data.updated_at) or 0
        age_minutes = (
            datetime.now(UTC) - data.fetched_at
        ).total_seconds() / 60

        remaining = zone.boost_minutes_remaining - unit_offset - age_minutes
        return max(round(remaining), 0)
