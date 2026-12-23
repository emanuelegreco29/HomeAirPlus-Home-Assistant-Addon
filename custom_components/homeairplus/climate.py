"""One thermostat per zone, plus one for the whole plant."""

from collections.abc import Coroutine
from typing import Any

from homeassistant.components.climate import ClimateEntity
from homeassistant.components.climate.const import ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature

from .client import zone_action
from .coordinator import HvacEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities(
        [PlantClimate(coordinator)]
        + [ZoneClimate(coordinator, number) for number in sorted(coordinator.data.zones)]
    )


class _HvacClimate(HvacEntity, ClimateEntity):
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    @property
    def _is_on(self) -> bool:
        raise NotImplementedError

    def _set_on(self, on: bool) -> Coroutine[Any, Any, None]:
        raise NotImplementedError

    def _set_target(self, value: float) -> Coroutine[Any, Any, None]:
        raise NotImplementedError

    @property
    def min_temp(self) -> float:
        return self.coordinator.client.min_target

    @property
    def max_temp(self) -> float:
        return self.coordinator.client.max_target

    @property
    def _season_mode(self) -> HVACMode:
        return HVACMode.HEAT if self.coordinator.data.plant.winter else HVACMode.COOL

    @property
    def hvac_modes(self) -> list[HVACMode]:
        return [HVACMode.OFF, self._season_mode]

    @property
    def hvac_mode(self) -> HVACMode:
        return self._season_mode if self._is_on else HVACMode.OFF

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        await self.coordinator.async_command(self._set_on(hvac_mode != HVACMode.OFF))

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(self._season_mode)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_temperature(self, **kwargs) -> None:
        if (value := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.coordinator.async_command(self._set_target(value))
        if (mode := kwargs.get("hvac_mode")) is not None:
            await self.async_set_hvac_mode(mode)


class ZoneClimate(_HvacClimate):
    def __init__(self, coordinator, number: int) -> None:
        super().__init__(coordinator, f"zone_{number}")
        self._number = number
        self._attr_name = coordinator.data.zones[number].name.capitalize()

    @property
    def available(self) -> bool:
        return super().available and self._number in self.coordinator.data.zones

    @property
    def _zone(self):
        return self.coordinator.data.zones[self._number]

    @property
    def _is_on(self) -> bool:
        return self._zone.on

    @property
    def native_current_temperature(self):
        return self._zone.current

    @property
    def native_target_temperature(self):
        return self._zone.target

    @property
    def hvac_action(self) -> HVACAction:
        return HVACAction(zone_action(self._zone, self.coordinator.data.plant))

    def _set_on(self, on: bool):
        return self.coordinator.client.set_zone_on(self._number, on)

    def _set_target(self, value: float):
        return self.coordinator.client.set_zone_target(self._number, value)


class PlantClimate(_HvacClimate):
    _attr_translation_key = "plant"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "plant")

    @property
    def _is_on(self) -> bool:
        return self.coordinator.data.plant.on

    @property
    def native_current_temperature(self):
        return self.coordinator.data.plant.return_air

    @property
    def native_target_temperature(self):
        return self.coordinator.data.plant.target

    def _set_on(self, on: bool):
        return self.coordinator.client.set_plant_on(on)

    def _set_target(self, value: float):
        return self.coordinator.client.set_plant_target(value)
