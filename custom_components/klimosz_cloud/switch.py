"""Explicit burner enable/disable with readback; never optimistically flips."""
from homeassistant.components.switch import SwitchEntity

from .control import async_write
from .entity import KlimoszEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([KlimoszBurnerSwitch(entry.runtime_data)])


class KlimoszBurnerSwitch(KlimoszEntity, SwitchEntity):
    _attr_translation_key = "burner_enabled"
    _attr_icon = "mdi:power"

    def __init__(self, coordinator):
        super().__init__(coordinator, "burner_enabled")

    @property
    def is_on(self):
        return self.coordinator.data.get("enabled")

    async def async_turn_on(self, **kwargs):
        await async_write(self, self.coordinator.client.set_enabled, True)

    async def async_turn_off(self, **kwargs):
        await async_write(self, self.coordinator.client.set_enabled, False)
