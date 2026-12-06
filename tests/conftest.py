"""Shared fixtures for the Climote integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.climate_climote import api
from custom_components.climate_climote.const import (
    CONF_BOOST_DURATION,
    CONF_CLIMOTE_ID,
    CONF_PASSWORD,
    CONF_REFRESH_INTERVAL,
    CONF_USERNAME,
    DOMAIN,
)

FIXTURES = Path(__file__).parent / "fixtures"

# Sanitised test credentials; never real values.
TEST_CLIMOTE_ID = "0850000000"
TEST_USERNAME = "user@example.com"
TEST_PASSWORD = "super-secret-password"

LOGIN_OK_HTML = (FIXTURES / "login_success.html").read_text()
LOGIN_FAIL_HTML = (FIXTURES / "login_failed.html").read_text()
SCHEDULE_XML = (FIXTURES / "schedule.xml").read_text()
STATUS_JSON = (FIXTURES / "status.json").read_text()


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in all tests."""
    yield


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a mock Climote config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Climote ******0000",
        unique_id=f"climote_{TEST_CLIMOTE_ID}",
        version=2,
        data={
            CONF_CLIMOTE_ID: TEST_CLIMOTE_ID,
            CONF_USERNAME: TEST_USERNAME,
            CONF_PASSWORD: TEST_PASSWORD,
        },
        options={
            CONF_REFRESH_INTERVAL: 24,
            CONF_BOOST_DURATION: "0.5",
        },
    )


def mock_climote_endpoints(
    aioclient_mock: AiohttpClientMocker,
    *,
    login_html: str = LOGIN_OK_HTML,
    schedule_xml: str = SCHEDULE_XML,
    status_json: str = STATUS_JSON,
) -> None:
    """Register happy-path mocks for every Climote endpoint."""
    aioclient_mock.post(api.LOGIN_URL, text=login_html)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.get(f"{api.GET_SCHEDULE_URL}12345", text=schedule_xml)
    aioclient_mock.get(api.STATUS_CACHED_URL, text=status_json)
    aioclient_mock.post(api.STATUS_FORCE_URL, text="")
    aioclient_mock.post(api.STATUS_RESPONSE_URL, text=status_json)
    aioclient_mock.post(api.BOOST_URL, text="1")
    aioclient_mock.post(api.SET_TEMP_URL, text="1")


async def setup_integration(hass, config_entry, aioclient_mock, **kwargs) -> None:
    """Set up the integration with mocked endpoints."""
    mock_climote_endpoints(aioclient_mock, **kwargs)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


def get_entity_id(hass, platform: str, unique_id: str) -> str:
    """Resolve an entity id from its unique id."""
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id, f"entity with unique id {unique_id} not registered"
    return entity_id
