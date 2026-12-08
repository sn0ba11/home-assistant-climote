"""Climate entities for Climote heating zones."""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_WHOLE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ClimoteRuntimeData
from .api import ClimoteError
from .const import DOMAIN
from .entity import ClimoteZoneEntity, async_boost_zone, async_stop_boost_zone

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up climate entities for zones that report temperature data."""
    runtime: ClimoteRuntimeData = hass.data[DOMAIN][entry.entry_id]
    # Climote commonly has two heating zones and a third hot-water zone.
    # Register both heating zones before the first cached network refresh so
    # existing entity IDs remain stable across restarts and connection errors.
    async_add_entities(
        [ClimoteZoneClimate(runtime, zone_id) for zone_id in (1, 2)],
        update_before_add=False,
    )


class ClimoteZoneClimate(ClimoteZoneEntity, ClimateEntity):
    """A Climote heating zone.

    HVACMode.HEAT reflects an active timed boost; setting it starts a boost
    with the zone's configured duration and OFF stops it. The dedicated boost
    button/select entities are the primary boost controls.
    """

    _attr_hvac_modes: ClassVar[list[HVACMode]] = [HVACMode.HEAT, HVACMode.OFF]
    _attr_max_temp = 30
    _attr_min_temp = 10
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_target_temperature_step = PRECISION_WHOLE
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

    def __init__(self, runtime: ClimoteRuntimeData, zone_id: int) -> None:
        """Initialise the climate entity."""
        super().__init__(runtime, zone_id, "climate")
        self._attr_name = self.zone_name

    @property
    def hvac_mode(self) -> HVACMode:
        """Return HEAT while the zone is active."""
        zone = self.zone
        if zone is not None and (zone.boosted or zone.burner_on):
            return HVACMode.HEAT
        return HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        """Return what the zone is actually doing."""
        zone = self.zone
        if zone is not None and (zone.burner_on or zone.boosted):
            return HVACAction.HEATING
        return HVACAction.OFF

    @property
    def native_current_temperature(self) -> float | None:
        """Return the measured temperature, or None when unknown."""
        if (zone := self.zone) is None:
            return None
        return zone.current_temperature

    @property
    def native_target_temperature(self) -> float | None:
        """Return the target temperature, or None when unknown."""
        if (zone := self.zone) is None:
            return None
        return zone.target_temperature

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Start or stop a boost for this zone."""
        if hvac_mode == HVACMode.HEAT:
            await async_boost_zone(self._runtime, self._zone_id)
        elif hvac_mode == HVACMode.OFF:
            await async_stop_boost_zone(self._runtime, self._zone_id)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set a new target temperature."""
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        try:
            await self._runtime.client.async_set_target_temperature(
                self._zone_id, temperature
            )
        except ClimoteError as err:
            raise HomeAssistantError(
                f"Failed to set temperature for {self.zone_name}: {err}"
            ) from err
        self.coordinator.apply_zone_changes(
            self._zone_id, target_temperature=float(temperature)
        )
