"""Protocol of the Home Air Plus (Eliwell) web server. No Home Assistant imports."""

from __future__ import annotations

import asyncio
import random  # nosec B311: only a cache-busting suffix
import xml.etree.ElementTree as ET  # nosec B405: page of a local device, expat limits expansion
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

READ_PATH = "/index.cgx"
MIN_TARGET = 15.0
MAX_TARGET = 30.0
# The controller sometimes accepts a write and puts the old value back within a
# second, so every write is read back and sent again if it did not stick.
CONFIRM_SECONDS = 1.5
WRITE_ATTEMPTS = 5

PLANT_ON = "s16416"
PLANT_TARGET = "t16422"
PLANT_SEASON = "i08972"

# zone: (installed, name, temperature, set-point, on/off, demand)
ZONES = {
    1: ("i09038", "t16554", "t08968", "t08984", "s09015", "t09122"),
    2: ("i09039", "t16562", "t08998", "t08994", "s09019", "t09123"),
    3: ("i09040", "t16570", "t09000", "t08999", "s09027", "t09124"),
    4: ("i09041", "t16578", "t09002", "t09001", "s09028", "t09125"),
    5: ("i09042", "t16586", "t09004", "t09003", "s09029", "t09126"),
    6: ("i09043", "t16594", "t09006", "t09005", "s09030", "t09127"),
}


class HvacError(Exception):
    """The machine answered with something that is not its data page."""


@dataclass(frozen=True)
class Zone:
    name: str
    on: bool
    current: float | None
    target: float | None
    demand: float | None


@dataclass(frozen=True)
class Plant:
    on: bool
    winter: bool
    target: float | None
    supply: float | None
    return_air: float | None
    valve: float | None
    fan: float | None


@dataclass(frozen=True)
class Snapshot:
    plant: Plant
    zones: dict[int, Zone]


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    # The controller reports -3276.x / -327.6x for a missing probe.
    return None if value < -300 else value


def _values(page: str) -> dict[str | None, str]:
    try:
        root = ET.fromstring(page.lstrip("\ufeff"))  # nosec B314
    except ET.ParseError as err:
        raise HvacError(f"Unexpected data page: {err}") from err
    return {node[0].text: (node[1].text or "") for node in root if len(node) == 2}


def parse(page: str) -> Snapshot:
    values = _values(page)
    try:
        plant = Plant(
            on=values[PLANT_ON] == "1",
            winter=values[PLANT_SEASON] == "1",
            target=_number(values[PLANT_TARGET]),
            supply=_number(values["t08963"]),
            return_air=_number(values["t08964"]),
            valve=_number(values["t08990"]),
            fan=_number(values["t08991"]),
        )
        zones = {}
        for number, (installed, name, current, target, switch, demand) in ZONES.items():
            if values[installed] != "1":
                continue
            zones[number] = Zone(
                name=values[name].strip(),
                on=values[switch] == "0",
                current=_number(values[current]),
                target=_number(values[target]),
                demand=_number(values[demand]),
            )
    except KeyError as err:
        raise HvacError(f"Unexpected data page: {err}") from err
    return Snapshot(plant, zones)


class HvacClient:
    def __init__(
        self,
        fetch: Callable[[str], Awaitable[str]],
        min_target: float = MIN_TARGET,
        max_target: float = MAX_TARGET,
    ) -> None:
        self._fetch = fetch
        self.min_target = min_target
        self.max_target = max_target
        self._zones: set[int] = set()
        self.sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
        self._latest: dict[str, object] = {}  # variable: token of the newest command

    async def read(self) -> Snapshot:
        snapshot = parse(await self._fetch(READ_PATH))
        self._zones = set(snapshot.zones)
        return snapshot

    async def _write(self, variable: str, value: str) -> None:
        token = self._latest[variable] = object()
        for _ in range(WRITE_ATTEMPTS):
            buster = random.randint(100000, 199999)  # nosec B311
            await self._fetch(f"/evo.xml?{variable}={value}?{buster}")
            await self.sleep(CONFIRM_SECONDS)
            if self._latest[variable] is not token:
                return  # a newer command took over
            current = _values(await self._fetch(READ_PATH)).get(variable)
            if current is not None and float(current) == float(value):
                return
        raise HvacError(f"The controller keeps reverting {variable}={value}")

    async def _zone_variables(self, number: int) -> tuple[str, ...]:
        if not self._zones:
            await self.read()
        if number not in self._zones:
            raise KeyError(number)
        return ZONES[number]

    def _target(self, value: float) -> str:
        if not self.min_target <= value <= self.max_target:
            raise ValueError(f"Set-point {value} outside {self.min_target}-{self.max_target}")
        return f"{value:.1f}"

    async def set_zone_target(self, number: int, value: float) -> None:
        text = self._target(value)
        await self._write((await self._zone_variables(number))[3], text)

    async def set_zone_on(self, number: int, on: bool) -> None:
        await self._write((await self._zone_variables(number))[4], "0" if on else "1")

    async def set_plant_target(self, value: float) -> None:
        await self._write(PLANT_TARGET, self._target(value))

    async def set_plant_on(self, on: bool) -> None:
        await self._write(PLANT_ON, "1" if on else "0")


def zone_action(zone: Zone, plant: Plant) -> str:
    """What a zone is doing now: off, idle, heating or cooling."""
    if not zone.on:
        return "off"
    if not plant.on or not zone.demand:
        return "idle"
    return "heating" if plant.winter else "cooling"
