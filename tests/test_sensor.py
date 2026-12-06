"""Tests for the boost remaining sensors and time helpers."""

from __future__ import annotations

import json

from homeassistant.const import STATE_UNKNOWN

from custom_components.climate_climote.util import clock_offset_minutes

from .conftest import (
    STATUS_JSON,
    TEST_CLIMOTE_ID,
    get_entity_id,
    setup_integration,
)


def test_clock_offset_minutes() -> None:
    """The clock helper handles normal, rollover and bad inputs."""
    assert clock_offset_minutes("16:00", "16:02") == 2
    assert clock_offset_minutes("16:00", "16:00") == 0
    # Midnight rollover: 23:58 -> 00:03 is five minutes, not -23 hours.
    assert clock_offset_minutes("23:58", "00:03") == 5
    # Small backwards skew stays small and negative.
    assert clock_offset_minutes("16:02", "16:00") == -2
    assert clock_offset_minutes("00:03", "23:58") == -5
    assert clock_offset_minutes(None, "16:00") is None
    assert clock_offset_minutes("16:00", "not-a-time") is None


async def test_boost_remaining_sensor(hass, config_entry, aioclient_mock) -> None:
    """Remaining minutes are corrected for the device clock offset."""
    await setup_integration(hass, config_entry, aioclient_mock)

    # Zone 1: 30 minutes reported, device clock 2 minutes behind the server
    # (unit_time 16:00, updated_at 16:02), fetched just now -> 28 minutes.
    state = hass.states.get(
        get_entity_id(hass, "sensor", f"climote_sensor_{TEST_CLIMOTE_ID}_1")
    )
    assert state.state == "28"

    # Zone 2 has no boost running.
    state = hass.states.get(
        get_entity_id(hass, "sensor", f"climote_sensor_{TEST_CLIMOTE_ID}_2")
    )
    assert state.state == STATE_UNKNOWN


async def test_boost_remaining_midnight_rollover(
    hass, config_entry, aioclient_mock
) -> None:
    """A boost spanning midnight does not produce a huge bogus offset."""
    status = json.loads(STATUS_JSON)
    status["unit_time"] = "23:58"
    status["updated_at"] = "00:03"
    await setup_integration(
        hass, config_entry, aioclient_mock, status_json=json.dumps(status)
    )

    state = hass.states.get(
        get_entity_id(hass, "sensor", f"climote_sensor_{TEST_CLIMOTE_ID}_1")
    )
    # 30 minutes reported, 5 minutes device-to-server lag across midnight.
    assert state.state == "25"
