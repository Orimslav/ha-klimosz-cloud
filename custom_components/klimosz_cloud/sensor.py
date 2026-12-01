"""Measurements and state sensors."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfMass, UnitOfTemperature, UnitOfTime

from .const import CONF_OUTSIDE_OFFSET
from .entity import KlimoszEntity

TEMPERATURES = ["boiler_temperature", "boiler_target", "dhw_temperature", "dhw_target", "outside_temperature",
                "return_temperature", "feeder_temperature", "flue_temperature", "co1_temperature", "co1_target", "co2_temperature", "co2_target"]
DESCRIPTIONS = [SensorEntityDescription(key=key, translation_key=key, device_class=SensorDeviceClass.TEMPERATURE,
                    native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT)
                for key in TEMPERATURES] + [
    SensorEntityDescription(key="burner_state", translation_key="burner_state", device_class=SensorDeviceClass.ENUM,
        options=["off", "starting", "stabilizing", "work", "support", "economy", "stopping", "unknown"], icon="mdi:fire"),
    SensorEntityDescription(key="operating_mode", translation_key="operating_mode", device_class=SensorDeviceClass.ENUM,
        options=["summer", "autumn", "winter", "winter_dhw", "winter_dhw_schedule", "auto", "unknown"], icon="mdi:calendar"),
    SensorEntityDescription(key="fan_output", translation_key="fan_output", native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT, icon="mdi:fan"),
    SensorEntityDescription(key="feeder_on_time", translation_key="feeder_on_time", native_unit_of_measurement=UnitOfTime.SECONDS, icon="mdi:timer"),
    SensorEntityDescription(key="feeder_pause_time", translation_key="feeder_pause_time", native_unit_of_measurement=UnitOfTime.SECONDS, icon="mdi:timer-pause"),
    # Season fuel consumption; the user resets it on the controller at the start of a season.
    SensorEntityDescription(key="fuel_counter", translation_key="fuel_counter", device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS, state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:sack"),
    SensorEntityDescription(key="heater_cycles", translation_key="heater_cycles",
        state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:counter"),
    SensorEntityDescription(key="heater_work_time", translation_key="heater_work_time", device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:timer-outline"),
    SensorEntityDescription(key="burner_work_time", translation_key="burner_work_time", device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS, state_class=SensorStateClass.TOTAL_INCREASING, icon="mdi:fire-circle"),
    SensorEntityDescription(key="error_bits", translation_key="error_bits", entity_category=EntityCategory.DIAGNOSTIC, icon="mdi:alert"),
    SensorEntityDescription(key="controller_version", translation_key="controller_version", entity_category=EntityCategory.DIAGNOSTIC, icon="mdi:chip"),
    SensorEntityDescription(key="updated_at", translation_key="updated_at", device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC),
]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([KlimoszSensor(entry.runtime_data, desc) for desc in DESCRIPTIONS])


class KlimoszSensor(KlimoszEntity, SensorEntity):
    def __init__(self, coordinator, description):
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self.requires_controller = description.key not in {"updated_at", "controller_version"}

    @property
    def native_value(self):
        value = self.coordinator.data.get(self._key)
        if self._key == "outside_temperature" and value is not None:
            return round(value + self._outside_offset, 1)
        return value

    @property
    def _outside_offset(self):
        return float(self.coordinator.config_entry.options.get(CONF_OUTSIDE_OFFSET, 0.0))

    @property
    def extra_state_attributes(self):
        if self._key == "error_bits":
            return {"alarms": self.coordinator.data.get("alarms", [])}
        if self._key == "outside_temperature":
            return {"controller_value": self.coordinator.data.get(self._key), "offset": self._outside_offset}
        if self._key == "burner_state":
            return {"controller_state": self.coordinator.data.get("controller_burner_state")}
        if self._key == "updated_at":
            return {"note": "Time of cloud read; not proof of physical telemetry freshness"}
        return None
