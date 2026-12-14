"""Data update coordinator for the Climote integration."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    ClimoteAuthError,
    ClimoteClient,
    ClimoteError,
    ClimoteResponseError,
    ClimoteStatus,
)
from .const import (
    CONF_REFRESH_INTERVAL,
    DEFAULT_REFRESH_INTERVAL,
    DOMAIN,
    sanitized_device_id,
)

_LOGGER = logging.getLogger(__name__)


def _safe_error_code(err: ClimoteError) -> str:
    """Classify a failure without logging response bodies, URLs or secrets."""
    if not isinstance(err, ClimoteResponseError):
        return type(err).__name__
    reason = str(err)
    codes = {
        "No cached status available": "no_cached_status",
        "Status response was not valid JSON": "invalid_json",
        "Status response contained no zone data": "missing_zone_data",
    }
    if reason in codes:
        return codes[reason]
    if match := re.match(r"^Climote returned HTTP ([1-5][0-9]{2})(?:\b|$)", reason):
        return f"http_{match.group(1)}"
    return "unexpected_portal_response"


class ClimoteDataUpdateCoordinator(DataUpdateCoordinator[ClimoteStatus]):
    """Coordinates polling of the Climote service.

    A forced refresh makes the Climote service contact the device over SMS,
    so the poll interval is measured in hours. The very first refresh uses the
    service's cached status so Home Assistant restarts do not trigger SMS
    round-trips; scheduled refreshes force a real device poll.
    """

    config_entry: ConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: ClimoteClient
    ) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{sanitized_device_id(client.climote_id)}",
            # Cached portal reads are inexpensive and do not send an SMS.
            update_interval=timedelta(minutes=5),
        )
        self.client = client
        # A forced portal refresh sends an SMS to the physical Climote hub.
        # NEVER run it every 5 minutes; respect the configured interval.
        self._force_interval = timedelta(
            hours=float(
                entry.options.get(CONF_REFRESH_INTERVAL, DEFAULT_REFRESH_INTERVAL)
            )
        )
        self._force_refresh_task: asyncio.Task[None] | None = None
        # Initial setup only fetches cached data, with no unsolicited SMS.
        self._last_forced_refresh: datetime | None = datetime.now(UTC)

    async def _async_update_data(self) -> ClimoteStatus:
        """Fetch the latest status from Climote."""
        try:
            status = await self.client.async_get_status(force=False)
            now = datetime.now(UTC)
            if (
                self._last_forced_refresh is None
                or now - self._last_forced_refresh >= self._force_interval
            ):
                self.schedule_force_refresh()
            return status
        except ClimoteAuthError as err:
            raise ConfigEntryAuthFailed(
                "Climote rejected the stored credentials"
            ) from err
        except ClimoteError as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Climote cached status failed (%s): retaining last state",
                    _safe_error_code(err),
                )
                return self.data
            raise UpdateFailed(
                f"Error fetching Climote status: {_safe_error_code(err)}"
            ) from err

    async def async_force_refresh(self) -> None:
        """Refresh from the physical controller in the background."""
        # Count attempts, not just successes. Otherwise a disconnected hub
        # or exhausted SMS allowance can cause a retry on every cached poll.
        self._last_forced_refresh = datetime.now(UTC)
        try:
            status = await asyncio.wait_for(
                self.client.async_get_status(force=True), timeout=135
            )
        except (TimeoutError, ClimoteError) as err:
            _LOGGER.warning("Climote physical refresh failed: %s", type(err).__name__)
            return
        self.async_set_updated_data(status)

    def schedule_force_refresh(self) -> None:
        """Start one physical refresh without blocking normal cached polling."""
        if self._force_refresh_task is not None and not self._force_refresh_task.done():
            return
        self._force_refresh_task = self.hass.async_create_task(
            self.async_force_refresh(), "climote physical status refresh"
        )

    def apply_zone_changes(self, zone_id: int, **changes: Any) -> None:
        """Apply confirmed zone changes to the coordinator data.

        Only called after the Climote service accepted a command; the device
        itself is not re-polled to avoid an SMS round-trip per command.
        """
        data = self.data
        if data is None or zone_id not in data.zones:
            return
        zones = dict(data.zones)
        zones[zone_id] = replace(zones[zone_id], **changes)
        self.async_set_updated_data(
            replace(data, zones=zones, fetched_at=datetime.now(UTC))
        )
