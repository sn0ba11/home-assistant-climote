"""Tests for the Climote diagnostics redaction."""

from __future__ import annotations

import json

from custom_components.climate_climote.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import (
    TEST_CLIMOTE_ID,
    TEST_PASSWORD,
    TEST_USERNAME,
    setup_integration,
)

REDACTED = "**REDACTED**"


async def test_diagnostics_redact_credentials(
    hass, config_entry, aioclient_mock
) -> None:
    """Diagnostics never contain credentials or the device id."""
    await setup_integration(hass, config_entry, aioclient_mock)

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)

    entry_data = diagnostics["entry"]["data"]
    assert entry_data["password"] == REDACTED
    assert entry_data["username"] == REDACTED
    assert entry_data["climote_id"] == REDACTED
    assert diagnostics["entry"]["unique_id"] == REDACTED

    # Belt and braces: no secret value anywhere in the payload.
    serialised = json.dumps(diagnostics, default=str)
    assert TEST_PASSWORD not in serialised
    assert TEST_USERNAME not in serialised
    assert TEST_CLIMOTE_ID not in serialised

    # Useful state is still present.
    assert diagnostics["zones"]["1"]["current_temperature"] == 17.0
    assert diagnostics["last_update_success"] is True
