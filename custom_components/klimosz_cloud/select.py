"""Heating mode (parameter 8); write command captured from the website."""
from homeassistant.components.select import SelectEntity

from .api import MODE_VALUES, MODES
from .control import async_write
from .entity import KlimoszEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([KlimoszModeSelect(entry.runtime_data)])


class KlimoszModeSelect(KlimoszEntity, SelectEntity):
    _attr_translation_key = "heating_mode"
    _attr_icon = "mdi:sun-snowflake-variant"

    def __init__(self, coordinator):
        super().__init__(coordinator, "heating_mode")
        self._attr_options = list(MODES.values())

    @property
    def current_option(self):
        mode = self.coordinator.data.get("operating_mode")
        return mode if mode in MODE_VALUES else None

    async def async_select_option(self, option):
        await async_write(self, self.coordinator.client.set_param, 8, MODE_VALUES[option])
