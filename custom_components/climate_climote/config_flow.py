"""Config flow for the Climote integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    ClimoteAuthError,
    ClimoteClient,
    ClimoteConnectionError,
    ClimoteError,
    ClimoteResponseError,
)
from .const import (
    CONF_BOOST_DURATION,
    CONF_CLIMOTE_ID,
    CONF_PASSWORD,
    CONF_REFRESH_INTERVAL,
    CONF_USERNAME,
    DEFAULT_BOOST_DURATION,
    DEFAULT_REFRESH_INTERVAL,
    DOMAIN,
    VALID_BOOST_VALUES,
    sanitized_device_id,
)

_LOGGER = logging.getLogger(__name__)

CONF_ACKNOWLEDGE_CLOUD = "acknowledge_cloud"

STEP_USER_DATA_SCHEMA = vol.Schema(
    {vol.Required(CONF_ACKNOWLEDGE_CLOUD, default=False): bool}
)

STEP_CREDENTIALS_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CLIMOTE_ID): TextSelector(),
        vol.Required(CONF_USERNAME): TextSelector(),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class ClimoteConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Climote config flow."""

    VERSION = 2

    async def _async_validate(
        self, climote_id: str, username: str, password: str
    ) -> str | None:
        """Try the credentials against Climote; return an error key or None."""
        client = ClimoteClient(
            async_create_clientsession(self.hass), climote_id, username, password
        )
        try:
            await client.async_validate()
        except ClimoteAuthError:
            return "invalid_auth"
        except ClimoteConnectionError:
            return "cannot_connect"
        except ClimoteResponseError:
            return "unexpected_response"
        except ClimoteError:
            # Deliberately no exception details: they could echo request data.
            _LOGGER.warning("Unexpected Climote credential validation failure")
            return "unknown"
        finally:
            await client.async_close()
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Explain prerequisites and SMS implications before asking for secrets."""
        if user_input is not None and user_input.get(CONF_ACKNOWLEDGE_CLOUD):
            return await self.async_step_credentials()
        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors={"base": "acknowledge_cloud"} if user_input is not None else {},
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Validate the provided portal credentials without exposing them."""
        errors: dict[str, str] = {}

        if user_input is not None:
            climote_id = user_input[CONF_CLIMOTE_ID].strip()
            await self.async_set_unique_id(f"climote_{climote_id}")
            self._abort_if_unique_id_configured()

            error = await self._async_validate(
                climote_id, user_input[CONF_USERNAME], user_input[CONF_PASSWORD]
            )
            if error is None:
                return self.async_create_entry(
                    title=f"Climote {sanitized_device_id(climote_id)}",
                    data={
                        CONF_CLIMOTE_ID: climote_id,
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                    options={
                        CONF_REFRESH_INTERVAL: DEFAULT_REFRESH_INTERVAL,
                        CONF_BOOST_DURATION: DEFAULT_BOOST_DURATION,
                    },
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="credentials",
            data_schema=STEP_CREDENTIALS_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Handle reauthentication after an authentication error."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for and validate new credentials."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            error = await self._async_validate(
                entry.data[CONF_CLIMOTE_ID],
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            if error is None:
                # Only the credentials are replaced; everything else in the
                # entry (climote id, options, unique id) is preserved.
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USERNAME: user_input[CONF_USERNAME],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )
            errors["base"] = error

        reauth_schema = vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME, default=entry.data.get(CONF_USERNAME)
                ): TextSelector(),
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=reauth_schema,
            errors=errors,
            description_placeholders={"device": entry.title},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Create the options flow."""
        return ClimoteOptionsFlow()


class ClimoteOptionsFlow(OptionsFlow):
    """Options flow: poll interval and default boost duration.

    Options never touch config entry data, so credentials are preserved.
    """

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_REFRESH_INTERVAL: int(user_input[CONF_REFRESH_INTERVAL]),
                    CONF_BOOST_DURATION: user_input[CONF_BOOST_DURATION],
                }
            )

        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_REFRESH_INTERVAL,
                    default=options.get(
                        CONF_REFRESH_INTERVAL, DEFAULT_REFRESH_INTERVAL
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=168,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="hours",
                    )
                ),
                vol.Required(
                    CONF_BOOST_DURATION,
                    default=options.get(CONF_BOOST_DURATION, DEFAULT_BOOST_DURATION),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=VALID_BOOST_VALUES,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
