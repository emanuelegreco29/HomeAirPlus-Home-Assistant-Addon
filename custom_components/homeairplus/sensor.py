"""Readings of the air handling unit."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature

from .coordinator import HvacEntity

SENSORS = (
    ("supply", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE),
    ("return_air", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE),
    ("valve", PERCENTAGE, None),
    ("fan", PERCENTAGE, None),
)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(PlantSensor(entry.runtime_data, *item) for item in SENSORS)


class PlantSensor(HvacEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, key, unit, device_class) -> None:
        super().__init__(coordinator, key)
        self._key = key
        self._attr_translation_key = key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class

    @property
    def native_value(self):
        return getattr(self.coordinator.data.plant, self._key)
