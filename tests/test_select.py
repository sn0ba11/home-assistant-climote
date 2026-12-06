"""Tests for the Climote boost duration selects."""

from __future__ import annotations

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.components.select import (
    ATTR_OPTION,
    SERVICE_SELECT_OPTION,
)
from homeassistant.components.select import (
    DOMAIN as SELECT_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID

from .conftest import TEST_CLIMOTE_ID, get_entity_id, setup_integration


async def test_select_controls_boost_duration(
    hass, config_entry, aioclient_mock
) -> None:
    """The selected duration is what the boost button sends."""
    await setup_integration(hass, config_entry, aioclient_mock)
    select_id = get_entity_id(
        hass, "select", f"climote_select_{TEST_CLIMOTE_ID}_2"
    )
    button_id = get_entity_id(
        hass, "button", f"climote_button_boost_{TEST_CLIMOTE_ID}_2"
    )

    # Defaults to the config entry option.
    assert hass.states.get(select_id).state == "0.5"

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: select_id, ATTR_OPTION: "2.0"},
        blocking=True,
    )
    assert hass.states.get(select_id).state == "2.0"

    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: button_id}, blocking=True
    )
    boost_calls = [
        call for call in aioclient_mock.mock_calls if call[1].path == "/manager/boost"
    ]
    assert boost_calls[0][2]["zoneIds[2]"] == "2.0"
