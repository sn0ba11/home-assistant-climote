"""Per-zone boost duration selection for the Climote integration."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ClimoteRuntimeData
from .const import (
    CONF_BOOST_DURATION,
    DEFAULT_BOOST_DURATION,
    DOMAIN,
    VALID_BOOST_VALUES,
)
from .entity import ClimoteZoneEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up boost duration selects for every zone."""
    runtime: ClimoteRuntimeData = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        ClimoteBoostDurationSelect(runtime, zone_id)
        for zone_id in runtime.coordinator.data.zones
    )


class ClimoteBoostDurationSelect(ClimoteZoneEntity, SelectEntity, RestoreEntity):
    """Boost duration (hours) used by the zone's boost button/climate entity.

    This is a local setting, not device state; it is restored on restart.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:clock"
    _attr_options = VALID_BOOST_VALUES

    def __init__(self, runtime: ClimoteRuntimeData, zone_id: int) -> None:
        """Initialise the select."""
        super().__init__(runtime, zone_id, "select")
        self._attr_name = f"{self.zone_name} Boost duration"
        default = str(
            runtime.coordinator.config_entry.options.get(
                CONF_BOOST_DURATION, DEFAULT_BOOST_DURATION
            )
        )
        self._attr_current_option = (
            default if default in VALID_BOOST_VALUES else DEFAULT_BOOST_DURATION
        )

    async def async_added_to_hass(self) -> None:
        """Restore the previously selected duration."""
        await super().async_added_to_hass()
        if (
            last_state := await self.async_get_last_state()
        ) is not None and last_state.state in VALID_BOOST_VALUES:
            self._attr_current_option = last_state.state
        self._runtime.boost_durations[self._zone_id] = float(
            self._attr_current_option
        )

    async def async_select_option(self, option: str) -> None:
        """Change the boost duration for this zone."""
        self._attr_current_option = option
        self._runtime.boost_durations[self._zone_id] = float(option)
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """The selection is local, so it is always available."""
        return True
