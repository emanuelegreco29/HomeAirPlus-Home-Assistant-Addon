"""Diagnostics download: the values read from the controller, no address."""

from dataclasses import asdict


async def async_get_config_entry_diagnostics(hass, entry):
    data = asdict(entry.runtime_data.data)
    for zone in data["zones"].values():
        zone.pop("name")  # room names are personal
    return {"options": dict(entry.options), "data": data}
