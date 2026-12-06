"""Tests for the Climote boost and stop-boost buttons."""

from __future__ import annotations

import pytest
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.components.climate import HVACMode
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.exceptions import HomeAssistantError

from custom_components.climate_climote import api

from .conftest import (
    LOGIN_OK_HTML,
    TEST_CLIMOTE_ID,
    get_entity_id,
    setup_integration,
)


async def test_boost_button(hass, config_entry, aioclient_mock) -> None:
    """Pressing boost posts the boost form and updates the climate state."""
    await setup_integration(hass, config_entry, aioclient_mock)
    button_id = get_entity_id(
        hass, "button", f"climote_button_boost_{TEST_CLIMOTE_ID}_2"
    )
    climate_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_2"
    )
    assert hass.states.get(climate_id).state == HVACMode.OFF

    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: button_id}, blocking=True
    )

    boost_calls = [
        call for call in aioclient_mock.mock_calls if call[1].path == "/manager/boost"
    ]
    assert boost_calls[0][2] == {
        "zoneIds[2]": "0.5",
        "cs_token_rf": "sanitised-csrf-token-value",
    }
    assert hass.states.get(climate_id).state == HVACMode.HEAT


async def test_stop_boost_button(hass, config_entry, aioclient_mock) -> None:
    """Pressing stop boost sends duration 0 and clears the boost state."""
    await setup_integration(hass, config_entry, aioclient_mock)
    button_id = get_entity_id(
        hass, "button", f"climote_button_stop_boost_{TEST_CLIMOTE_ID}_1"
    )
    climate_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_1"
    )
    assert hass.states.get(climate_id).state == HVACMode.HEAT

    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: button_id}, blocking=True
    )

    boost_calls = [
        call for call in aioclient_mock.mock_calls if call[1].path == "/manager/boost"
    ]
    assert boost_calls[0][2]["zoneIds[1]"] == "0"
    # Stopping the boost doesn't instantly turn off a burner that Climote
    # still reports as active; the UI continues showing physical heat.
    assert hass.states.get(climate_id).state == HVACMode.HEAT


async def test_boost_button_failure_raises(
    hass, config_entry, aioclient_mock
) -> None:
    """A rejected boost raises and leaves the climate state untouched."""
    await setup_integration(hass, config_entry, aioclient_mock)
    button_id = get_entity_id(
        hass, "button", f"climote_button_boost_{TEST_CLIMOTE_ID}_2"
    )
    climate_id = get_entity_id(
        hass, "climate", f"climote_climate_{TEST_CLIMOTE_ID}_2"
    )

    aioclient_mock.clear_requests()
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.post(api.BOOST_URL, status=500)

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: button_id}, blocking=True
        )

    assert hass.states.get(climate_id).state == HVACMode.OFF
