"""Per-zone heating activity sensors for the Climote integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ClimoteRuntimeData
from .const import DOMAIN
from .entity import ClimoteZoneEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Expose heating activity for the fixed first heating zone."""
    runtime: ClimoteRuntimeData = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [ClimoteHeatingRunningBinarySensor(runtime, 1)],
        update_before_add=False,
    )



class ClimoteBurnerBinarySensor(ClimoteZoneEntity, BinarySensorEntity):
    """True while Climote reports the zone burner as active."""

    _attr_device_class = BinarySensorDeviceClass.HEAT

    def __init__(self, runtime: ClimoteRuntimeData, zone_id: int) -> None:
        """Initialise a burner activity sensor."""
        super().__init__(runtime, zone_id, "binary_sensor_burner")
        self._attr_name = f"{self.zone_name} Burner"

    @property
    def is_on(self) -> bool | None:
        """Return actual burner state reported by Climote."""
        if (zone := self.zone) is None:
            return None
        return zone.burner_on



class ClimoteHeatingRunningBinarySensor(BinarySensorEntity):
    """True while the living heating is logically running."""

    _attr_device_class = BinarySensorDeviceClass.HEAT
    _attr_has_entity_name = True

    def __init__(self, runtime: ClimoteRuntimeData, zone_id: int) -> None:
        """Initialise the heating-running sensor."""
        self._runtime = runtime
        self._zone_id = zone_id
        self._attr_unique_id = (
            f"climote_binary_sensor_running_{runtime.client.climote_id}_{zone_id}"
        )
        self._attr_name = "Heating Running"

    @property
    def is_on(self) -> bool:
        """Use the same corrected active-state logic as the climate entity."""
        data = self._runtime.coordinator.data
        zone = data.zones.get(self._zone_id) if data is not None else None
        return bool(zone is not None and (zone.boosted or zone.burner_on))

    async def async_added_to_hass(self) -> None:
        """Refresh state whenever the Climote coordinator changes."""
        self.async_on_remove(
            self._runtime.coordinator.async_add_listener(self.async_write_ha_state)
        )
