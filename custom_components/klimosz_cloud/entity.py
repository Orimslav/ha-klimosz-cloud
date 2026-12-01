"""Shared entity identity and availability."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class KlimoszEntity(CoordinatorEntity):
    _attr_has_entity_name = True
    requires_controller = True

    def __init__(self, coordinator, key):
        super().__init__(coordinator)
        self._key = key
        data = coordinator.data
        self._attr_unique_id = f"{data['device_id']}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, data["device_id"])}, name="Klimosz",
            manufacturer="Klimosz", model=data["device_model"],
            sw_version=data["controller_version"], configuration_url="https://www.i-klimosz.pl/solmain",
        )

    @property
    def available(self):
        return super().available and (not self.requires_controller or self.coordinator.data.get("connected", False))
