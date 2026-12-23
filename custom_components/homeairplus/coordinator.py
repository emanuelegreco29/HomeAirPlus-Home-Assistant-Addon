"""Polling of the Home Air Plus web server."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)
from yarl import URL

from .client import HvacClient, HvacError, Snapshot
from .const import CONF_MAX_TEMP, CONF_MIN_TEMP, CONF_SCAN_INTERVAL, DOMAIN, SCAN_SECONDS

_LOGGER = logging.getLogger(__name__)
_ERRORS = (aiohttp.ClientError, TimeoutError, HvacError)


def base_url(host: str, port: int) -> str:
    return f"http://{host}:{port}"


def make_client(hass: HomeAssistant, host: str, port: int, **limits: float) -> HvacClient:
    session = async_get_clientsession(hass)
    lock = asyncio.Lock()  # the controller's web server is tiny: one request at a time

    async def fetch(path: str) -> str:
        async with lock:
            # encoded=True keeps the second "?" of evo.xml writes as it is.
            url = URL(f"{base_url(host, port)}{path}", encoded=True)
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as response:
                response.raise_for_status()
                return (await response.read()).decode("utf-8-sig", "replace")

    return HvacClient(fetch, **limits)


class HvacCoordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=entry.options.get(CONF_SCAN_INTERVAL, SCAN_SECONDS)),
        )
        limits = {}
        if CONF_MIN_TEMP in entry.options:
            limits["min_target"] = entry.options[CONF_MIN_TEMP]
        if CONF_MAX_TEMP in entry.options:
            limits["max_target"] = entry.options[CONF_MAX_TEMP]
        self.client = make_client(hass, entry.data[CONF_HOST], entry.data[CONF_PORT], **limits)

    async def _async_update_data(self) -> Snapshot:
        try:
            return await self.client.read()
        except _ERRORS as err:
            raise UpdateFailed(str(err)) from err

    async def async_command(self, command) -> None:
        try:
            await command
        except (*_ERRORS, ValueError, KeyError) as err:
            raise HomeAssistantError(f"Comando non riuscito: {err}") from err
        await self.async_request_refresh()


class HvacEntity(CoordinatorEntity[HvacCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: HvacCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id  # pyright: ignore[reportOptionalMemberAccess]
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Home Air Plus",
            manufacturer="Eliwell",
        )
