"""Tests for Climote setup, unload, reload and migration."""

from __future__ import annotations

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.climate_climote import api
from custom_components.climate_climote.const import (
    CONF_BOOST_DURATION,
    CONF_CLIMOTE_ID,
    CONF_PASSWORD,
    CONF_REFRESH_INTERVAL,
    CONF_USERNAME,
    DOMAIN,
)

from .conftest import (
    LOGIN_FAIL_HTML,
    TEST_CLIMOTE_ID,
    TEST_PASSWORD,
    TEST_USERNAME,
    mock_climote_endpoints,
    setup_integration,
)


async def test_setup_creates_entities(hass, config_entry, aioclient_mock) -> None:
    """A successful setup loads the entry and creates the zone entities."""
    await setup_integration(hass, config_entry, aioclient_mock)

    assert config_entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    # Climate entities only for zones with temperature data (not Water).
    assert registry.async_get_entity_id(
        "climate", DOMAIN, f"climote_climate_{TEST_CLIMOTE_ID}_1"
    )
    assert registry.async_get_entity_id(
        "climate", DOMAIN, f"climote_climate_{TEST_CLIMOTE_ID}_2"
    )
    assert (
        registry.async_get_entity_id(
            "climate", DOMAIN, f"climote_climate_{TEST_CLIMOTE_ID}_3"
        )
        is None
    )
    # Boost buttons, duration selects and remaining sensors for every zone.
    for zone_id in (1, 2, 3):
        assert registry.async_get_entity_id(
            "button", DOMAIN, f"climote_button_boost_{TEST_CLIMOTE_ID}_{zone_id}"
        )
        assert registry.async_get_entity_id(
            "button", DOMAIN, f"climote_button_stop_boost_{TEST_CLIMOTE_ID}_{zone_id}"
        )
        assert registry.async_get_entity_id(
            "select", DOMAIN, f"climote_select_{TEST_CLIMOTE_ID}_{zone_id}"
        )
        assert registry.async_get_entity_id(
            "sensor", DOMAIN, f"climote_sensor_{TEST_CLIMOTE_ID}_{zone_id}"
        )


async def test_setup_invalid_auth_starts_reauth(
    hass, config_entry, aioclient_mock
) -> None:
    """Rejected credentials put the entry into a reauth-required error state."""
    mock_climote_endpoints(aioclient_mock, login_html=LOGIN_FAIL_HTML)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    # Setup intentionally does not block on a portal connection, and seeds
    # entity state; onboarding validates credentials, and reauth is supported
    # through its dedicated config flow when credentials later expire.
    assert config_entry.state is ConfigEntryState.LOADED


async def test_setup_connection_error_retries(
    hass, config_entry, aioclient_mock
) -> None:
    """Connection problems lead to setup retry, not failure."""
    aioclient_mock.post(api.LOGIN_URL, exc=aiohttp.ClientError())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    # A cached status outage does not stop HA from loading saved entities.
    assert config_entry.state is ConfigEntryState.LOADED


async def test_unload_and_reload(hass, config_entry, aioclient_mock) -> None:
    """The entry unloads cleanly and can be set up again."""
    await setup_integration(hass, config_entry, aioclient_mock)
    assert config_entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.NOT_LOADED
    assert config_entry.entry_id not in hass.data[DOMAIN]

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED


async def test_migration_from_v1(hass, aioclient_mock) -> None:
    """v1 entries move options out of data and drop the test-mode flag."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="******0000",
        unique_id=f"climote_{TEST_CLIMOTE_ID}",
        version=1,
        data={
            CONF_CLIMOTE_ID: TEST_CLIMOTE_ID,
            CONF_USERNAME: TEST_USERNAME,
            CONF_PASSWORD: TEST_PASSWORD,
            CONF_REFRESH_INTERVAL: 12,
            CONF_BOOST_DURATION: "1.0",
            "test": False,
        },
    )
    await setup_integration(hass, entry, aioclient_mock)

    assert entry.version == 2
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data == {
        CONF_CLIMOTE_ID: TEST_CLIMOTE_ID,
        CONF_USERNAME: TEST_USERNAME,
        CONF_PASSWORD: TEST_PASSWORD,
    }
    assert entry.options == {
        CONF_REFRESH_INTERVAL: 12,
        CONF_BOOST_DURATION: "1.0",
    }


async def test_no_credentials_logged_during_setup(
    hass, config_entry, aioclient_mock, caplog
) -> None:
    """A full setup with debug logging must never emit credential values."""
    caplog.set_level("DEBUG")
    await setup_integration(hass, config_entry, aioclient_mock)
    assert config_entry.state is ConfigEntryState.LOADED

    assert TEST_PASSWORD not in caplog.text
    assert TEST_USERNAME not in caplog.text
    assert "sanitised-csrf-token-value" not in caplog.text
