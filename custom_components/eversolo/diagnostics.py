"""Diagnostics support for Eversolo."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .api import EversoloApiClientError
from .coordinator import EversoloConfigEntry

TO_REDACT = {
    CONF_HOST,
    "host",
    "ip",
    "mac",
    "duuid",
    "net_mac",
    "wif_mac",
    "password",
    "passwd",
    "pwd",
    "user",
    "username",
}


async def _async_safe_read(coro: Any) -> Any:
    """Run an optional diagnostic read, returning an error marker on failure."""
    try:
        return await coro
    except EversoloApiClientError as err:
        return {"error": str(err)}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EversoloConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    data = coordinator.data

    raw_model = await _async_safe_read(coordinator.client.async_get_device_model())
    raw_knob = await _async_safe_read(
        coordinator.client.async_get_knob_setting_option()
    )

    payload: dict[str, Any] = {
        "entry": {
            "title": entry.title,
            "version": entry.version,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "capabilities_settled": coordinator.capabilities_settled,
        },
        "device": asdict(coordinator.device),
        "capabilities": (
            asdict(data.capabilities) if data.capabilities is not None else None
        ),
        "playback": asdict(data.playback),
        "volume": asdict(data.volume),
        "processing": asdict(data.processing),
        "visualization": asdict(data.visualization),
        "settings": dict(data.settings),
        "raw_probes": {
            "getModel": raw_model,
            "getKnobSettingOption": raw_knob,
        },
    }

    return async_redact_data(payload, TO_REDACT)
