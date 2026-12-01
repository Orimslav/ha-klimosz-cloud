"""Numeric controller parameters whose write command was captured from the website."""
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import EntityCategory, UnitOfTemperature

from .api import WRITABLE
from .control import async_write
from .entity import KlimoszEntity


@dataclass(frozen=True, kw_only=True)
class KlimoszNumberDescription(NumberEntityDescription):
    address: int


def _temperature(key, address, icon):
    low, high = WRITABLE[address]
    return KlimoszNumberDescription(key=key, translation_key=key, address=address, icon=icon,
                                    device_class=NumberDeviceClass.TEMPERATURE,
                                    native_unit_of_measurement=UnitOfTemperature.CELSIUS,
                                    native_min_value=low, native_max_value=high, native_step=1, mode=NumberMode.BOX)


DESCRIPTIONS = [
    _temperature("co1_setpoint", 1, "mdi:radiator"),
    _temperature("dhw_setpoint", 3, "mdi:water-boiler"),
    KlimoszNumberDescription(key="co1_curve", translation_key="co1_curve", address=4, icon="mdi:chart-bell-curve",
                             native_min_value=WRITABLE[4][0], native_max_value=WRITABLE[4][1], native_step=1,
                             mode=NumberMode.BOX, entity_category=EntityCategory.CONFIG),
    KlimoszNumberDescription(key="co1_shift", translation_key="co1_shift", address=5, icon="mdi:home-thermometer",
                             device_class=NumberDeviceClass.TEMPERATURE,
                             native_unit_of_measurement=UnitOfTemperature.CELSIUS,
                             native_min_value=WRITABLE[5][0], native_max_value=WRITABLE[5][1], native_step=1,
                             mode=NumberMode.BOX, entity_category=EntityCategory.CONFIG),
]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([KlimoszNumber(entry.runtime_data, desc) for desc in DESCRIPTIONS])


class KlimoszNumber(KlimoszEntity, NumberEntity):
    entity_description: KlimoszNumberDescription

    def __init__(self, coordinator, description):
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.coordinator.data.get(self._key)

    async def async_set_native_value(self, value):
        await async_write(self, self.coordinator.client.set_param, self.entity_description.address, int(value))
