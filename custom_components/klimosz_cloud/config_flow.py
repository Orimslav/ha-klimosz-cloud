"""Configure credentials through the Home Assistant UI."""
import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .api import ApiError, AuthenticationError, KlimoszClient
from .const import CONF_OUTSIDE_OFFSET, DEFAULT_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


def validate_input(data):
    client = KlimoszClient(data[CONF_USERNAME], data[CONF_PASSWORD])
    try:
        return client.fetch()
    finally:
        client.close()


def credentials_schema(username="", include_interval=False):
    fields = {
        vol.Required(CONF_USERNAME, default=username): str,
        vol.Required(CONF_PASSWORD): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
    }
    if include_interval:
        fields[vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_INTERVAL)] = vol.All(vol.Coerce(int), vol.Range(min=15, max=300))
    return vol.Schema(fields)


class KlimoszConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        reason = ""
        if user_input is not None:
            try:
                data = await self.hass.async_add_executor_job(validate_input, user_input)
            except AuthenticationError as exc:
                _LOGGER.warning("Klimosz login rejected: %s", exc)
                errors["base"] = "invalid_auth"
            except ApiError as exc:
                _LOGGER.warning("Klimosz setup failed: %s", exc, exc_info=_LOGGER.isEnabledFor(logging.DEBUG))
                errors["base"] = "cannot_connect"
                reason = str(exc)
            except Exception:
                _LOGGER.exception("Unexpected error while setting up Klimosz")
                errors["base"] = "unknown"
                reason = "see Home Assistant log"
            else:
                await self.async_set_unique_id(data["device_id"])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Klimosz", data=user_input)
        return self.async_show_form(step_id="user", data_schema=credentials_schema(include_interval=True), errors=errors,
                                    description_placeholders={"reason": reason})

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        errors = {}
        reason = ""
        entry = self._get_reauth_entry()
        if user_input is not None:
            try:
                data = await self.hass.async_add_executor_job(validate_input, user_input)
            except AuthenticationError as exc:
                _LOGGER.warning("Klimosz login rejected: %s", exc)
                errors["base"] = "invalid_auth"
            except ApiError as exc:
                _LOGGER.warning("Klimosz setup failed: %s", exc, exc_info=_LOGGER.isEnabledFor(logging.DEBUG))
                errors["base"] = "cannot_connect"
                reason = str(exc)
            except Exception:
                _LOGGER.exception("Unexpected error while setting up Klimosz")
                errors["base"] = "unknown"
                reason = "see Home Assistant log"
            else:
                await self.async_set_unique_id(data["device_id"])
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
        return self.async_show_form(step_id="reauth_confirm", data_schema=credentials_schema(entry.data[CONF_USERNAME]), errors=errors,
                                    description_placeholders={"reason": reason})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return KlimoszOptionsFlow()


class KlimoszOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        options = self.config_entry.options
        interval = options.get(CONF_SCAN_INTERVAL, self.config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_INTERVAL))
        offset = options.get(CONF_OUTSIDE_OFFSET, 0.0)
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL, default=interval): vol.All(vol.Coerce(int), vol.Range(min=15, max=300)),
            vol.Required(CONF_OUTSIDE_OFFSET, default=offset): selector.NumberSelector(selector.NumberSelectorConfig(
                min=-10, max=10, step=0.1, unit_of_measurement="°C", mode=selector.NumberSelectorMode.BOX)),
        }))
