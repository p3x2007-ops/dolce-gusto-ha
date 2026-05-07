"""Config flow for Dolce Gusto integration."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import CONF_CAPSOLVER_KEY, CONF_EMAIL, CONF_PASSWORD, DOMAIN


class DolceGustoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Dolce Gusto."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step — ask for email and password."""
        errors: dict[str, str] = {}

        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_EMAIL].lower())
            self._abort_if_unique_id_configured()

            return self.async_create_entry(
                title=user_input[CONF_EMAIL],
                data=user_input,
            )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Optional(CONF_CAPSOLVER_KEY, default=""): str,
                }
            ),
            errors=errors,
        )
