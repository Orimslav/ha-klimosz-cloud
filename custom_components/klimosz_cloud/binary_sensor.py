"""Connection and alarm indicators."""
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory

from .entity import KlimoszEntity

DESCRIPTIONS = [
    BinarySensorEntityDescription(key="connected", translation_key="connected", device_class=BinarySensorDeviceClass.CONNECTIVITY,
                                  entity_category=EntityCategory.DIAGNOSTIC),
    BinarySensorEntityDescription(key="alarm", translation_key="alarm", device_class=BinarySensorDeviceClass.PROBLEM),
]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([KlimoszBinarySensor(entry.runtime_data, desc) for desc in DESCRIPTIONS])


class KlimoszBinarySensor(KlimoszEntity, BinarySensorEntity):
    def __init__(self, coordinator, description):
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self.requires_controller = description.key != "connected"

    @property
    def is_on(self):
        return self.coordinator.data.get(self._key)
