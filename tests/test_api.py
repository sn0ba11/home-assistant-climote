"""Tests for the Climote API client."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.climate_climote import api
from custom_components.climate_climote.api import (
    ClimoteAuthError,
    ClimoteClient,
    ClimoteConnectionError,
    ClimoteResponseError,
    ClimoteTimeoutError,
)

from .conftest import (
    LOGIN_FAIL_HTML,
    LOGIN_OK_HTML,
    SCHEDULE_XML,
    STATUS_JSON,
    TEST_CLIMOTE_ID,
    TEST_PASSWORD,
    TEST_USERNAME,
)


def make_client(hass: HomeAssistant, **kwargs) -> ClimoteClient:
    """Create a client backed by the mocked session."""
    return ClimoteClient(
        async_get_clientsession(hass),
        TEST_CLIMOTE_ID,
        TEST_USERNAME,
        TEST_PASSWORD,
        poll_interval=0,
        poll_timeout=0.05,
        **kwargs,
    )


async def test_login_posts_climote_field_mapping(hass, aioclient_mock) -> None:
    """The unusual Climote form field mapping must be preserved."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")

    client = make_client(hass)
    await client.async_validate()

    login_call = aioclient_mock.mock_calls[0]
    assert login_call[0] == "POST"
    # Climote's form: "username" carries the device id, "password" the
    # account username and "passcode" the account password.
    assert login_call[2] == {
        "username": TEST_CLIMOTE_ID,
        "password": TEST_USERNAME,
        "passcode": TEST_PASSWORD,
    }


async def test_login_invalid_credentials(hass, aioclient_mock) -> None:
    """A re-displayed login form means the credentials were rejected."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_FAIL_HTML)

    client = make_client(hass)
    with pytest.raises(ClimoteAuthError):
        await client.async_validate()


async def test_login_missing_token_field(hass, aioclient_mock) -> None:
    """Unexpected login HTML (no CSRF token input) raises a response error."""
    aioclient_mock.post(api.LOGIN_URL, text="<html><body>maintenance</body></html>")

    client = make_client(hass)
    with pytest.raises(ClimoteResponseError):
        await client.async_validate()


async def test_login_token_not_first_input(hass, aioclient_mock) -> None:
    """The token must be found by name, not by being the first input."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")

    client = make_client(hass)
    await client.async_validate()
    # LOGIN_OK_HTML's first input is a search box; success proves lookup
    # is by the cs_token_rf name attribute.
    assert client._token == "sanitised-csrf-token-value"


async def test_login_timeout(hass, aioclient_mock) -> None:
    """Timeouts surface as ClimoteTimeoutError."""
    aioclient_mock.post(api.LOGIN_URL, exc=TimeoutError())

    client = make_client(hass)
    with pytest.raises(ClimoteTimeoutError):
        await client.async_validate()


async def test_login_connection_error(hass, aioclient_mock) -> None:
    """Network failures surface as ClimoteConnectionError."""
    aioclient_mock.post(api.LOGIN_URL, exc=aiohttp.ClientError())

    client = make_client(hass)
    with pytest.raises(ClimoteConnectionError):
        await client.async_validate()


async def test_get_zones(hass, aioclient_mock) -> None:
    """Zones are parsed from the schedule XML linked on the login page."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.get(f"{api.GET_SCHEDULE_URL}12345", text=SCHEDULE_XML)

    client = make_client(hass)
    zones = await client.async_get_zones()
    assert zones == {1: "Living", 2: "Bedrooms", 3: "Water"}


async def test_get_zones_malformed_schedule_falls_back(hass, aioclient_mock) -> None:
    """Broken schedule XML falls back to zone ids from the cached status."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.get(f"{api.GET_SCHEDULE_URL}12345", text="<not-xml")
    aioclient_mock.get(api.STATUS_CACHED_URL, text=STATUS_JSON)

    client = make_client(hass)
    zones = await client.async_get_zones()
    assert zones == {1: "Zone 1", 2: "Zone 2", 3: "Zone 3"}


async def test_forced_status_poll_timeout(hass, aioclient_mock) -> None:
    """The device never answering the forced poll raises a timeout."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.post(api.STATUS_FORCE_URL, text="")
    aioclient_mock.post(api.STATUS_RESPONSE_URL, text="0")

    client = make_client(hass)
    with pytest.raises(ClimoteTimeoutError):
        await client.async_get_status(force=True)


async def test_forced_status_success(hass, aioclient_mock) -> None:
    """A forced status poll parses the JSON answer."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.post(api.STATUS_FORCE_URL, text="")
    aioclient_mock.post(api.STATUS_RESPONSE_URL, text=STATUS_JSON)

    client = make_client(hass)
    status = await client.async_get_status(force=True)

    zone1 = status.zones[1]
    assert zone1.current_temperature == 17.0
    assert zone1.target_temperature == 21.0
    assert zone1.boosted is True
    assert zone1.burner_on is True
    assert zone1.boost_minutes_remaining == 30

    # "--" and false temperatures must become None, not 0 degrees C.
    assert status.zones[2].current_temperature is None
    assert status.zones[3].current_temperature is None
    # A thermostat of 0 means the zone has no target temperature.
    assert status.zones[3].target_temperature is None


async def test_double_encoded_cached_status(hass, aioclient_mock) -> None:
    """The manager endpoint may return the status object as a JSON string."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.get(api.STATUS_CACHED_URL, text=json.dumps(STATUS_JSON))

    client = make_client(hass)
    status = await client.async_get_status(force=False)

    assert status.zones[1].boosted is True
    assert status.zones[1].burner_on is True


async def test_cached_status_accepts_live_boost_field_without_status() -> None:
    """The currently observed portal layout uses boost/hold, not status."""
    payload = {
        "zone1": {
            "burner": 0,
            "boost": "01",
            "hold": "00",
            "temperature": "19",
            "thermostat": 21,
        },
        "zone2": {
            "burner": 1,
            "boost": "00",
            "hold": "00",
            "temperature": "--",
            "thermostat": 0,
        },
        "zone3": {
            "burner": 0,
            "boost": "00",
            "hold": "00",
            "temperature": "0",
            "thermostat": 0,
        },
    }
    parsed = api.parse_status_payload(
        payload, {1: "Living", 2: "Zone 2", 3: "Water"}, datetime.now(UTC)
    )
    assert parsed.zones[1].boosted is True
    assert parsed.zones[1].current_temperature == 19
    assert parsed.zones[2].burner_on is True
    assert parsed.zones[2].boosted is False
    assert parsed.zones[2].current_temperature is None
    assert parsed.zones[3].boosted is False


async def test_cached_status_retries_one_transient_empty_response(
    hass, aioclient_mock
) -> None:
    """A transient missing cache must not trigger an SMS/forced refresh."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    responses = iter(("0", STATUS_JSON))

    async def next_cached_response(method, url, data):
        return AiohttpClientMockResponse(method, url, text=next(responses))

    aioclient_mock.get(api.STATUS_CACHED_URL, side_effect=next_cached_response)

    client = make_client(hass)
    status = await client.async_get_status(force=False)
    assert len(status.zones) == 3
    assert aioclient_mock.call_count == 4  # login, 2 cached reads, logout


async def test_malformed_status_response(hass, aioclient_mock) -> None:
    """Non-JSON status output raises a response error."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.get(api.STATUS_CACHED_URL, text="<html>error</html>")

    client = make_client(hass)
    with pytest.raises(ClimoteResponseError):
        await client.async_get_status(force=False)


async def test_status_without_zones(hass, aioclient_mock) -> None:
    """A JSON response without zone entries raises a response error."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.get(api.STATUS_CACHED_URL, text='{"holiday": "00"}')

    client = make_client(hass)
    with pytest.raises(ClimoteResponseError):
        await client.async_get_status(force=False)


async def test_boost_and_temperature_form_data(hass, aioclient_mock) -> None:
    """Write commands carry the CSRF token and the expected form fields."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.post(api.BOOST_URL, text="1")
    aioclient_mock.post(api.SET_TEMP_URL, text="1")

    client = make_client(hass)
    await client.async_boost(2, 1.0)
    await client.async_stop_boost(2)
    await client.async_set_target_temperature(1, 21)

    boost_calls = [
        call for call in aioclient_mock.mock_calls if call[1].path == "/manager/boost"
    ]
    assert boost_calls[0][2] == {
        "zoneIds[2]": "1.0",
        "cs_token_rf": "sanitised-csrf-token-value",
    }
    assert boost_calls[1][2] == {
        "zoneIds[2]": "0",
        "cs_token_rf": "sanitised-csrf-token-value",
    }

    temp_calls = [
        call
        for call in aioclient_mock.mock_calls
        if call[1].path == "/manager/temperature"
    ]
    assert temp_calls[0][2] == {
        "temp-set-input[1]": "21",
        "do": "Set",
        "cs_token_rf": "sanitised-csrf-token-value",
    }


async def test_command_http_error(hass, aioclient_mock) -> None:
    """An HTTP error on a command raises instead of reporting success."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")
    aioclient_mock.post(api.BOOST_URL, status=500)

    client = make_client(hass)
    with pytest.raises(ClimoteResponseError):
        await client.async_boost(1, 0.5)


async def test_no_credentials_in_exceptions_or_logs(
    hass, aioclient_mock, caplog
) -> None:
    """Neither exceptions nor logs may contain any credential value."""
    caplog.set_level("DEBUG")
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_FAIL_HTML)

    client = make_client(hass)
    with pytest.raises(ClimoteAuthError) as excinfo:
        await client.async_validate()

    for secret in (TEST_PASSWORD, TEST_USERNAME, TEST_CLIMOTE_ID):
        assert secret not in str(excinfo.value)
        assert secret not in caplog.text
