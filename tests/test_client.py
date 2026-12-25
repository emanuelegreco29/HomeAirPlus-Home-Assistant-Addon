import asyncio
import unittest
import urllib.request

from custom_components.homeairplus.client import (
    SETTLE_SECONDS,
    HvacClient,
    HvacError,
    zone_action,
)
from tests.fake_machine import FakeMachine


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.machine = FakeMachine()
        self.addCleanup(self.machine.close)

        async def fetch(path):
            with urllib.request.urlopen(self.machine.url + path, timeout=5) as r:
                return r.read().decode("utf-8-sig")

        self.client = HvacClient(fetch)

    def read(self):
        return asyncio.run(self.client.read())

    def test_reads_only_installed_zones(self):
        zones = self.read().zones
        self.assertEqual([1, 2, 3, 4], sorted(zones))
        self.assertEqual("ZONA A", zones[1].name)
        self.assertEqual("ZONA D", zones[4].name)

    def test_zone_values(self):
        zones = self.read().zones
        self.assertFalse(zones[1].on)
        self.assertTrue(zones[2].on)
        self.assertEqual(24.0, zones[2].target)
        self.assertEqual(25.0, zones[4].target)
        self.assertIsInstance(zones[1].current, float)
        self.assertEqual(100, zones[2].demand)

    def test_plant_values(self):
        plant = self.read().plant
        self.assertTrue(plant.on)
        self.assertTrue(plant.winter)
        self.assertEqual(22.0, plant.target)
        for value in (plant.supply, plant.return_air, plant.valve, plant.fan):
            self.assertIsInstance(value, float)

    def test_sensor_fault_value_is_none(self):
        self.machine.apply("t08968", "-3276.8")
        self.assertIsNone(self.read().zones[1].current)

    def test_set_zone_target_writes_one_decimal(self):
        asyncio.run(self.client.set_zone_target(2, 21.5))
        self.assertRegex(self.machine.requests[-1], r"^/evo\.xml\?t08994=21\.5\?\d{6}$")
        self.assertEqual(21.5, self.read().zones[2].target)

    def test_zone_on_is_zero_on_the_wire(self):
        asyncio.run(self.client.set_zone_on(1, True))
        self.assertRegex(self.machine.requests[-1], r"^/evo\.xml\?s09015=0\?")
        self.assertTrue(self.read().zones[1].on)
        asyncio.run(self.client.set_zone_on(1, False))
        self.assertFalse(self.read().zones[1].on)

    def test_plant_writes(self):
        asyncio.run(self.client.set_plant_on(False))
        asyncio.run(self.client.set_plant_target(20))
        self.assertRegex(self.machine.requests[-2], r"^/evo\.xml\?s16416=0\?")
        self.assertRegex(self.machine.requests[-1], r"^/evo\.xml\?t16422=20\.0\?")

    def test_out_of_range_target_is_refused_without_writing(self):
        for bad in (5, 40):
            with self.assertRaises(ValueError):
                asyncio.run(self.client.set_zone_target(1, bad))
        with self.assertRaises(KeyError):
            asyncio.run(self.client.set_zone_on(5, True))
        self.assertEqual([], [r for r in self.machine.requests if "evo.xml" in r])

    def test_zone_action(self):
        data = self.read()
        self.assertEqual("off", zone_action(data.zones[1], data.plant))
        self.assertEqual("heating", zone_action(data.zones[2], data.plant))
        self.machine.apply("t09123", "0")
        data = self.read()
        self.assertEqual("idle", zone_action(data.zones[2], data.plant))
        self.machine.apply("t09123", "50")
        self.machine.apply("i08972", "0")
        data = self.read()
        self.assertEqual("cooling", zone_action(data.zones[2], data.plant))
        self.machine.apply("s16416", "0")
        data = self.read()
        self.assertEqual("idle", zone_action(data.zones[2], data.plant))

    def test_custom_limits(self):
        client = HvacClient(self.client._fetch, min_target=18, max_target=25)
        with self.assertRaises(ValueError):
            asyncio.run(client.set_plant_target(17.5))
        asyncio.run(client.set_plant_target(25))
        self.assertRegex(self.machine.requests[-1], r"^/evo\.xml\?t16422=25\.0\?")

    def test_stale_value_right_after_a_write_is_ignored(self):
        # The controller can report the old value again a few seconds after a write.
        now = [100.0]
        client = self.client
        client.clock = lambda: now[0]
        asyncio.run(client.set_zone_on(2, False))
        asyncio.run(client.set_zone_target(2, 21.0))
        for elapsed, switch, target in ((0, "1", "21.0"), (5, "0", "24.0"), (10, "1", "21.0")):
            now[0] = 100.0 + elapsed
            self.machine.apply("s09019", switch)
            self.machine.apply("t08994", target)
            zone = asyncio.run(client.read()).zones[2]
            self.assertFalse(zone.on, elapsed)
            self.assertEqual(21.0, zone.target, elapsed)

    def test_machine_value_wins_after_the_settle_time(self):
        now = [100.0]
        client = self.client
        client.clock = lambda: now[0]
        asyncio.run(client.set_plant_on(False))
        self.machine.apply("s16416", "1")  # switched back on at the wall
        now[0] += SETTLE_SECONDS + 1
        self.assertTrue(asyncio.run(client.read()).plant.on)

    def test_failed_write_is_not_shown_as_done(self):
        async def fetch(path):
            if "evo.xml" in path:
                raise TimeoutError
            return await self.client._fetch(path)

        client = HvacClient(fetch)
        with self.assertRaises(TimeoutError):
            asyncio.run(client.set_zone_on(2, False))
        self.assertTrue(asyncio.run(client.read()).zones[2].on)

    def test_unreadable_page_raises(self):
        self.machine.xml = "<html>rebooting"
        with self.assertRaises(HvacError):
            self.read()


if __name__ == "__main__":
    unittest.main()
