"""Tests for the Climote climate entities."""

from __future__ import annotations

from datetime import timedelta

import aiohttp
import pytest
from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate import (
    DOMAIN as CLIMATE_DOMAIN,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.climate_climote import api
from custom_components.climate_climote.climate import ClimoteZoneClimate

from .conftest import (
    LOGIN_OK_HTML,
    TEST_CLIMOTE_ID,
    get_entity_id,
    setup_integration,
)


def test_uses_native_temperature_entity_properties() -> None:
    """Avoid the deprecated climate properties removed in HA 2027.11."""
    properties = ClimoteZoneClimate.__dict__
    assert "native_current_temperature" in properties
    assert "native_target_temperature" in properties
    assert "_attr_native_temperature_unit" in properties
    assert "current_temperature" not in properties
    assert "target_temperature" not in properties
    assert "_attr_temperature_unit" not in properties


async def test_climate_states(hass, config_entry, aioclient_mock) -> None:
    """Zone state, action and temperatures come from the coordinator."""
    await setup_integration(hass, config_entry, aioclient_mock)

    living = hass.states.get(
        get_entity_id(hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_1")
    )
    assert living.state == HVACMode.HEAT
    assert living.attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING
    assert living.attributes[ATTR_CURRENT_TEMPERATURE] == 17.0
    assert living.attributes[ATTR_TEMPERATURE] == 21.0

    bedrooms = hass.states.get(
        get_entity_id(hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_2")
    )
    assert bedrooms.state == HVACMode.OFF
    assert bedrooms.attributes[ATTR_HVAC_ACTION] == HVACAction.OFF
    # "--" from Climote must surface as unknown, not 0 degrees C.
    assert bedrooms.attributes[ATTR_CURRENT_TEMPERATURE] is None
    assert bedrooms.attributes[ATTR_TEMPERATURE] == 19.0


async def test_set_temperature(hass, config_entry, aioclient_mock) -> None:
    """Setting a target temperature posts the right form and updates state."""
    await setup_integration(hass, config_entry, aioclient_mock)
    entity_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_1"
    )

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: entity_id, ATTR_TEMPERATURE: 23},
        blocking=True,
    )

    temp_calls = [
        call
        for call in aioclient_mock.mock_calls
        if call[1].path == "/manager/temperature"
    ]
    assert temp_calls[0][2] == {
        "temp-set-input[1]": "23",
        "do": "Set",
        "cs_token_rf": "sanitised-csrf-token-value",
    }
    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_TEMPERATURE] == 23.0


async def test_set_temperature_failure_not_applied(
    hass, config_entry, aioclient_mock
) -> None:
    """A failed command raises and does not change the shown target."""
    await setup_integration(hass, config_entry, aioclient_mock)
    entity_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_1"
    )

    aioclient_mock.clear_requests()
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.post(api.SET_TEMP_URL, status=500)

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_TEMPERATURE,
            {ATTR_ENTITY_ID: entity_id, ATTR_TEMPERATURE: 25},
            blocking=True,
        )

    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_TEMPERATURE] == 21.0


async def test_hvac_mode_off_stops_boost(hass, config_entry, aioclient_mock) -> None:
    """Setting OFF sends a stop-boost command (duration 0)."""
    await setup_integration(hass, config_entry, aioclient_mock)
    entity_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_1"
    )

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: entity_id, "hvac_mode": HVACMode.OFF},
        blocking=True,
    )

    boost_calls = [
        call for call in aioclient_mock.mock_calls if call[1].path == "/manager/boost"
    ]
    assert boost_calls[0][2]["zoneIds[1]"] == "0"
    # Climote still reports the burner running immediately after acceptance.
    assert hass.states.get(entity_id).state == HVACMode.HEAT


async def test_hvac_mode_heat_starts_boost(hass, config_entry, aioclient_mock) -> None:
    """Setting HEAT starts a boost with the configured default duration."""
    await setup_integration(hass, config_entry, aioclient_mock)
    entity_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_2"
    )

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HVAC_MODE,
        {ATTR_ENTITY_ID: entity_id, "hvac_mode": HVACMode.HEAT},
        blocking=True,
    )

    boost_calls = [
        call for call in aioclient_mock.mock_calls if call[1].path == "/manager/boost"
    ]
    assert boost_calls[0][2]["zoneIds[2]"] == "0.5"
    assert hass.states.get(entity_id).state == HVACMode.HEAT


async def test_entities_retain_last_state_on_cached_update_failure(
    hass, config_entry, aioclient_mock, freezer
) -> None:
    """A transient portal outage preserves the last known state."""
    await setup_integration(hass, config_entry, aioclient_mock)
    entity_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_1"
    )
    assert hass.states.get(entity_id).state == HVACMode.HEAT

    aioclient_mock.clear_requests()
    aioclient_mock.post(api.LOGIN_URL, exc=aiohttp.ClientError())

    freezer.tick(timedelta(hours=25))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == HVACMode.HEAT
