"""Buttons to start and stop timed boosts on Climote zones."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import ClimoteRuntimeData
from .const import DOMAIN
from .entity import ClimoteZoneEntity, async_boost_zone, async_stop_boost_zone


@dataclass(frozen=True, kw_only=True)
class ClimoteButtonEntityDescription(ButtonEntityDescription):
    """Describes a Climote zone button."""

    press_fn: Callable[[ClimoteRuntimeData, int], Awaitable[None]]
    name_suffix: str


BUTTON_DESCRIPTIONS: tuple[ClimoteButtonEntityDescription, ...] = (
    ClimoteButtonEntityDescription(
        key="boost",
        icon="mdi:radiator",
        press_fn=async_boost_zone,
        name_suffix="Boost",
    ),
    ClimoteButtonEntityDescription(
        key="stop_boost",
        icon="mdi:radiator-off",
        press_fn=async_stop_boost_zone,
        name_suffix="Stop boost",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up boost buttons for every zone."""
    runtime: ClimoteRuntimeData = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        ClimoteZoneButton(runtime, zone_id, description)
        for zone_id in runtime.coordinator.data.zones
        for description in BUTTON_DESCRIPTIONS
    )


class ClimoteZoneButton(ClimoteZoneEntity, ButtonEntity):
    """A button that starts or stops a timed boost for one zone."""

    entity_description: ClimoteButtonEntityDescription

    def __init__(
        self,
        runtime: ClimoteRuntimeData,
        zone_id: int,
        description: ClimoteButtonEntityDescription,
    ) -> None:
        """Initialise the button."""
        super().__init__(runtime, zone_id, f"button_{description.key}")
        self.entity_description = description
        self._attr_name = f"{self.zone_name} {description.name_suffix}"

    async def async_press(self) -> None:
        """Run the button action; raises HomeAssistantError on failure."""
        await self.entity_description.press_fn(self._runtime, self._zone_id)
