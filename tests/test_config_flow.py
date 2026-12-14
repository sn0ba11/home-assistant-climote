"""Tests for the Climote config, reauth and options flows."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.climate_climote import api
from custom_components.climate_climote import config_flow as climote_config_flow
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
    LOGIN_OK_HTML,
    TEST_CLIMOTE_ID,
    TEST_PASSWORD,
    TEST_USERNAME,
    setup_integration,
)

USER_INPUT = {
    CONF_CLIMOTE_ID: TEST_CLIMOTE_ID,
    CONF_USERNAME: TEST_USERNAME,
    CONF_PASSWORD: TEST_PASSWORD,
}


async def start_credentials_flow(hass) -> dict:
    """Complete the preflight acknowledgement and enter credentials next."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"acknowledge_cloud": True}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "credentials"
    return result


async def test_user_must_acknowledge_sms_dependency(hass) -> None:
    """User cannot proceed through onboarding without confirming costs."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"acknowledge_cloud": False}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "acknowledge_cloud"}


async def test_user_flow_success(hass, aioclient_mock) -> None:
    """Valid credentials create an entry with credentials in data only."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_OK_HTML)
    aioclient_mock.get(api.LOGOUT_URL, text="")

    result = await start_credentials_flow(hass)

    with_setup_blocked = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert with_setup_blocked["type"] is FlowResultType.CREATE_ENTRY
    assert with_setup_blocked["title"] == "Climote ******0000"
    assert with_setup_blocked["data"] == USER_INPUT
    assert with_setup_blocked["options"] == {
        CONF_REFRESH_INTERVAL: 24,
        CONF_BOOST_DURATION: "0.5",
    }


async def test_user_flow_invalid_auth(hass, aioclient_mock) -> None:
    """Rejected credentials show the invalid_auth error."""
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_FAIL_HTML)

    result = await start_credentials_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


@pytest.mark.parametrize("login_html", [LOGIN_OK_HTML, LOGIN_FAIL_HTML])
async def test_credentials_validation_closes_its_private_cookie_session(
    hass, aioclient_mock, monkeypatch, login_html
) -> None:
    """Validation must neither share cookies nor leak a session on failure."""
    created_sessions = []
    create_session = climote_config_flow.async_create_clientsession

    def track_created_session(hass):
        session = create_session(hass)
        created_sessions.append(session)
        return session

    monkeypatch.setattr(
        climote_config_flow, "async_create_clientsession", track_created_session
    )
    shared_session = async_get_clientsession(hass)
    aioclient_mock.post(api.LOGIN_URL, text=login_html)
    if login_html == LOGIN_OK_HTML:
        aioclient_mock.get(api.LOGOUT_URL, text="")

    result = await start_credentials_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is (
        FlowResultType.CREATE_ENTRY
        if login_html == LOGIN_OK_HTML
        else FlowResultType.FORM
    )
    assert len(created_sessions) == 1
    assert created_sessions[0] is not shared_session
    assert created_sessions[0].closed
    assert not shared_session.closed


async def test_user_flow_cannot_connect(hass, aioclient_mock) -> None:
    """Connection failures show the cannot_connect error."""
    aioclient_mock.post(api.LOGIN_URL, exc=aiohttp.ClientError())

    result = await start_credentials_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_unexpected_html(hass, aioclient_mock) -> None:
    """Changed login page HTML shows the unexpected_response error."""
    aioclient_mock.post(api.LOGIN_URL, text="<html>maintenance page</html>")

    result = await start_credentials_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unexpected_response"}


async def test_user_flow_duplicate_aborts(
    hass, config_entry, aioclient_mock
) -> None:
    """Configuring the same Climote device twice aborts."""
    config_entry.add_to_hass(hass)

    result = await start_credentials_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_credentials(
    hass, config_entry, aioclient_mock
) -> None:
    """Reauth replaces credentials and preserves the rest of the entry."""
    await setup_integration(hass, config_entry, aioclient_mock)

    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "new-user@example.com", CONF_PASSWORD: "new-password"},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data == {
        CONF_CLIMOTE_ID: TEST_CLIMOTE_ID,
        CONF_USERNAME: "new-user@example.com",
        CONF_PASSWORD: "new-password",
    }
    assert config_entry.options[CONF_REFRESH_INTERVAL] == 24


async def test_options_flow_preserves_credentials(
    hass, config_entry, aioclient_mock
) -> None:
    """Changing an option must not touch the stored credentials."""
    await setup_integration(hass, config_entry, aioclient_mock)

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_REFRESH_INTERVAL: 12, CONF_BOOST_DURATION: "2.0"},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options == {
        CONF_REFRESH_INTERVAL: 12,
        CONF_BOOST_DURATION: "2.0",
    }
    assert config_entry.data == {
        CONF_CLIMOTE_ID: TEST_CLIMOTE_ID,
        CONF_USERNAME: TEST_USERNAME,
        CONF_PASSWORD: TEST_PASSWORD,
    }


async def test_flow_does_not_log_credentials(hass, aioclient_mock, caplog) -> None:
    """Submitted credentials never appear in logs, even on failure."""
    caplog.set_level("DEBUG")
    aioclient_mock.post(api.LOGIN_URL, text=LOGIN_FAIL_HTML)

    result = await start_credentials_flow(hass)
    await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert TEST_PASSWORD not in caplog.text
    assert TEST_USERNAME not in caplog.text
