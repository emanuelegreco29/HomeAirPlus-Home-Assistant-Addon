"""Setup from the UI: the address of the bridge in front of the controller."""

# Home Assistant aliases voluptuous to probatio at runtime; the type checker cannot know.
# pyright: reportArgumentType=false

from __future__ import annotations

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback

from .client import MAX_TARGET, MIN_TARGET, HvacError
from .const import (
    CONF_MAX_TEMP,
    CONF_MIN_TEMP,
    CONF_SCAN_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    SCAN_SECONDS,
)
from .coordinator import make_client


class HomeAirPlusFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:  # noqa: ARG004
        return HomeAirPlusOptionsFlow()

    async def _async_check(self, user_input) -> tuple[dict, dict]:
        data = {CONF_HOST: user_input[CONF_HOST].strip(), CONF_PORT: user_input[CONF_PORT]}
        try:
            await make_client(self.hass, data[CONF_HOST], data[CONF_PORT]).read()
        except aiohttp.ClientError, TimeoutError, HvacError, ValueError:
            return data, {"base": "cannot_connect"}
        return data, {}

    def _form(self, step_id: str, defaults: dict, errors: dict):
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED)): str,
                vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    async def async_step_user(self, user_input=None):
        errors: dict = {}
        if user_input is not None:
            data, errors = await self._async_check(user_input)
            if not errors:
                await self.async_set_unique_id(f"{data[CONF_HOST]}:{data[CONF_PORT]}".lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Home Air Plus", data=data)
        return self._form("user", user_input or {}, errors)

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors: dict = {}
        if user_input is not None:
            data, errors = await self._async_check(user_input)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=f"{data[CONF_HOST]}:{data[CONF_PORT]}".lower(),
                    data=data,
                )
        return self._form("reconfigure", user_input or dict(entry.data), errors)


class HomeAirPlusOptionsFlow(OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        errors: dict = {}
        if user_input is not None:
            if user_input[CONF_MIN_TEMP] < user_input[CONF_MAX_TEMP]:
                return self.async_create_entry(data=user_input)
            errors["base"] = "invalid_limits"

        current = self.config_entry.options
        temperature = vol.All(vol.Coerce(float), vol.Range(min=5, max=40))
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL, default=current.get(CONF_SCAN_INTERVAL, SCAN_SECONDS)
                ): vol.All(vol.Coerce(int), vol.Range(min=10, max=600)),
                vol.Required(
                    CONF_MIN_TEMP, default=current.get(CONF_MIN_TEMP, MIN_TARGET)
                ): temperature,
                vol.Required(
                    CONF_MAX_TEMP, default=current.get(CONF_MAX_TEMP, MAX_TARGET)
                ): temperature,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
