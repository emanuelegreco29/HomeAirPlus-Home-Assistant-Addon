"""Home Assistant side: config flow and entities, against the fake machine."""

import urllib.request
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.components.climate import HVACAction, HVACMode
from homeassistant.exceptions import HomeAssistantError

from custom_components.homeairplus import climate, config_flow, sensor
from custom_components.homeairplus.client import HvacClient
from custom_components.homeairplus.coordinator import HvacCoordinator, base_url
from tests.fake_machine import FakeMachine


@pytest.fixture
def machine():
    fake = FakeMachine()
    yield fake
    fake.close()


def _client(machine):
    async def fetch(path):
        with urllib.request.urlopen(machine.url + path, timeout=5) as response:
            return response.read().decode("utf-8-sig")

    return HvacClient(fetch)


async def _coordinator(machine):
    client = _client(machine)
    coordinator = MagicMock()
    coordinator.client = client
    coordinator.data = await client.read()
    coordinator.config_entry.entry_id = "entry"
    coordinator.config_entry.options = {}

    async def command(awaitable):
        await awaitable
        coordinator.data = await client.read()

    coordinator.async_command = command
    return coordinator


async def _entities(module, coordinator):
    added = []
    entry = MagicMock(runtime_data=coordinator)
    await module.async_setup_entry(MagicMock(), entry, added.extend)
    return added


def test_base_url_omits_default_port():
    assert base_url("10.0.0.5", 80) == "http://10.0.0.5:80"
    assert base_url("bridge.local", 8080) == "http://bridge.local:8080"


async def test_one_thermostat_per_zone_plus_plant(machine):
    entities = await _entities(climate, await _coordinator(machine))
    assert [e.unique_id for e in entities] == [
        "entry_plant",
        "entry_zone_1",
        "entry_zone_2",
        "entry_zone_3",
        "entry_zone_4",
    ]
    assert entities[1].name == "Zona a"
    assert (entities[1].min_temp, entities[1].max_temp) == (15.0, 30.0)


async def test_zone_state_and_commands(machine):
    zone = (await _entities(climate, await _coordinator(machine)))[1]
    assert zone.hvac_modes == [HVACMode.OFF, HVACMode.HEAT]
    assert zone.hvac_mode == HVACMode.OFF
    await zone.async_turn_on()
    assert zone.hvac_mode == HVACMode.HEAT
    assert zone.hvac_action in (HVACAction.IDLE, HVACAction.HEATING)
    await zone.async_set_temperature(temperature=21)
    assert zone.native_target_temperature == 21.0


async def test_summer_offers_cooling(machine):
    machine.apply("i08972", "0")
    plant = (await _entities(climate, await _coordinator(machine)))[0]
    assert plant.hvac_modes == [HVACMode.OFF, HVACMode.COOL]


async def test_sensors(machine):
    coordinator = await _coordinator(machine)
    sensors = await _entities(sensor, coordinator)
    assert [s.translation_key for s in sensors] == ["supply", "return_air", "valve", "fan"]
    assert sensors[0].native_value == coordinator.data.plant.supply


async def test_command_failure_becomes_ha_error(machine):
    from custom_components.homeairplus.coordinator import HvacCoordinator

    coordinator = MagicMock()
    with pytest.raises(HomeAssistantError):
        await HvacCoordinator.async_command(
            coordinator, _client(machine).set_plant_target(99)
        )


def _flow():
    flow = config_flow.HomeAirPlusFlow()
    flow.hass = MagicMock()
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock()
    return flow


async def test_flow_creates_entry(machine):
    with patch.object(config_flow, "make_client", return_value=_client(machine)):
        result = await _flow().async_step_user({"host": " 10.0.0.5 ", "port": 80})
    assert result["type"] == "create_entry"
    assert result["data"] == {"host": "10.0.0.5", "port": 80}


async def test_flow_reports_unreachable_bridge(machine):
    machine.xml = "not the controller"
    with patch.object(config_flow, "make_client", return_value=_client(machine)):
        result = await _flow().async_step_user({"host": "10.0.0.5", "port": 80})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_options_reject_inverted_limits():
    flow = config_flow.HomeAirPlusOptionsFlow()
    bad = {"scan_interval": 30, "min_temp": 25, "max_temp": 20}
    with patch.object(
        config_flow.HomeAirPlusOptionsFlow,
        "config_entry",
        MagicMock(options={}),
        create=True,
    ):
        result = await flow.async_step_init(bad)
    assert result["errors"] == {"base": "invalid_limits"}


def test_options_reload_the_entry():
    from homeassistant.config_entries import OptionsFlowWithReload

    assert issubclass(config_flow.HomeAirPlusOptionsFlow, OptionsFlowWithReload)


async def test_diagnostics_hide_room_names(machine):
    from custom_components.homeairplus.diagnostics import async_get_config_entry_diagnostics

    coordinator = await _coordinator(machine)
    entry = MagicMock(runtime_data=coordinator, options={})
    result = await async_get_config_entry_diagnostics(MagicMock(), entry)
    assert "ZONA" not in str(result)


async def test_uses_native_temperature_properties(machine):
    zone = (await _entities(climate, await _coordinator(machine)))[2]
    assert zone.native_temperature_unit == "°C"
    assert zone.native_current_temperature == 23.4
    assert zone.native_target_temperature == 24.0
    legacy = {"temperature_unit", "current_temperature", "target_temperature"}
    for cls in type(zone).__mro__:
        if cls.__module__ == climate.__name__:
            assert not legacy & set(vars(cls)) - {"__doc__"}


async def test_options_allow_polling_every_five_seconds():
    flow = config_flow.HomeAirPlusOptionsFlow()
    with patch.object(
        config_flow.HomeAirPlusOptionsFlow,
        "config_entry",
        MagicMock(options={}),
        create=True,
    ):
        result = await flow.async_step_init()
    schema = result["data_schema"]
    limits = {"min_temp": 15, "max_temp": 30}
    assert schema({"scan_interval": 5, **limits})["scan_interval"] == 5
    with pytest.raises(vol.Invalid):
        schema({"scan_interval": 4, **limits})


async def test_command_refreshes_at_once():
    # The debounced request_refresh would leave the second of two commands on screen late.
    coordinator = MagicMock()
    coordinator.async_refresh = AsyncMock()

    async def command():
        return None

    await HvacCoordinator.async_command(coordinator, command())
    coordinator.async_refresh.assert_awaited_once()
