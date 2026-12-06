"""Physical SMS refreshes must honour the user's configured rate limit."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

from custom_components.climate_climote.coordinator import (
    ClimoteDataUpdateCoordinator,
)

from .conftest import TEST_CLIMOTE_ID


def test_default_interval_does_not_send_sms_immediately(hass, config_entry) -> None:
    """Cached reads run every 5 minutes; physical polls default to 24 h."""
    client = AsyncMock()
    client.climote_id = TEST_CLIMOTE_ID
    coordinator = ClimoteDataUpdateCoordinator(hass, config_entry, client)

    assert coordinator.update_interval == timedelta(minutes=5)
    assert coordinator._force_interval == timedelta(hours=24)
    assert coordinator._last_forced_refresh is not None
    assert datetime.now(UTC) - coordinator._last_forced_refresh < timedelta(minutes=1)


def test_user_physical_interval_is_used(hass, config_entry) -> None:
    """Configured physical interval replaces the default rather than 5 min."""
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        config_entry, options={"interval": 12, "boost": "0.5"}
    )
    client = AsyncMock()
    client.climote_id = TEST_CLIMOTE_ID
    coordinator = ClimoteDataUpdateCoordinator(hass, config_entry, client)
    assert coordinator._force_interval == timedelta(hours=12)


async def test_failed_physical_refresh_is_throttled(hass, config_entry) -> None:
    """Even a failed SMS status check starts the configured cooldown."""
    client = AsyncMock()
    client.climote_id = TEST_CLIMOTE_ID
    client.async_get_status.side_effect = TimeoutError
    coordinator = ClimoteDataUpdateCoordinator(hass, config_entry, client)
    coordinator._last_forced_refresh = datetime.now(UTC) - timedelta(hours=25)

    await coordinator.async_force_refresh()

    client.async_get_status.assert_awaited_once_with(force=True)
    assert datetime.now(UTC) - coordinator._last_forced_refresh < timedelta(minutes=1)
