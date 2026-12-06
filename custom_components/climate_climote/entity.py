"""Shared entity helpers for the Climote integration."""

from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ClimoteRuntimeData
from .api import ClimoteError, ClimoteZoneStatus
from .const import DOMAIN, HUB_NAME, MANUFACTURER, MODEL
from .coordinator import ClimoteDataUpdateCoordinator


def climote_device_info(climote_id: str) -> DeviceInfo:
    """Return the device info for the Climote hub."""
    return DeviceInfo(
        identifiers={(DOMAIN, climote_id)},
        name=HUB_NAME,
        manufacturer=MANUFACTURER,
        model=MODEL,
    )


async def async_boost_zone(runtime: ClimoteRuntimeData, zone_id: int) -> None:
    """Start a boost for a zone using its configured duration."""
    hours = runtime.boost_hours_for(zone_id)
    try:
        await runtime.client.async_boost(zone_id, hours)
    except ClimoteError as err:
        raise HomeAssistantError(f"Failed to boost zone {zone_id}: {err}") from err
    runtime.coordinator.apply_zone_changes(
        zone_id, boosted=True, boost_minutes_remaining=int(hours * 60)
    )


async def async_stop_boost_zone(runtime: ClimoteRuntimeData, zone_id: int) -> None:
    """Stop an active boost for a zone."""
    try:
        await runtime.client.async_stop_boost(zone_id)
    except ClimoteError as err:
        raise HomeAssistantError(
            f"Failed to stop boost for zone {zone_id}: {err}"
        ) from err
    runtime.coordinator.apply_zone_changes(
        zone_id, boosted=False, boost_minutes_remaining=None
    )


class ClimoteZoneEntity(CoordinatorEntity[ClimoteDataUpdateCoordinator]):
    """Base class for coordinator-backed per-zone Climote entities."""

    _attr_has_entity_name = True

    def __init__(
        self, runtime: ClimoteRuntimeData, zone_id: int, unique_id_kind: str
    ) -> None:
        """Initialise the zone entity."""
        super().__init__(runtime.coordinator)
        self._runtime = runtime
        self._zone_id = zone_id
        climote_id = runtime.client.climote_id
        # Unique id layout is kept compatible with pre-3.0 releases so
        # existing entities keep their history.
        self._attr_unique_id = f"climote_{unique_id_kind}_{climote_id}_{zone_id}"
        self._attr_device_info = climote_device_info(climote_id)

    @property
    def zone(self) -> ClimoteZoneStatus | None:
        """Return the current status for this zone, if known."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.zones.get(self._zone_id)

    @property
    def zone_name(self) -> str:
        """Return the label for this zone."""
        return self._runtime.client.zone_names.get(
            self._zone_id, f"Zone {self._zone_id}"
        )

    @property
    def available(self) -> bool:
        """Keep registered entities present through partial Climote responses."""
        return super().available
