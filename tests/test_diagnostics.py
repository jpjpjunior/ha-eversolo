"""Diagnostics tests: full redacted snapshot and graceful probe failures."""

from __future__ import annotations

import aiohttp
from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.eversolo.diagnostics import async_get_config_entry_diagnostics

from .helpers import GET_KNOB_OPTION, GET_MODEL, HOST, prime_device, setup_integration


async def test_diagnostics_returns_redacted_snapshot(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Diagnostics includes state, settings, and probes while redacting host/MACs."""
    prime_device(aioclient_mock)
    entry = await setup_integration(hass)

    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert diag["entry"]["data"]["host"] == REDACTED
    assert diag["device"]["net_mac"] == REDACTED
    assert diag["device"]["wif_mac"] == REDACTED
    assert diag["device"]["model"] == "DMP-A8 Gen 2"
    assert diag["capabilities"]["has_cd"] is True
    assert diag["coordinator"]["last_update_success"] is True
    assert "system_settings" in diag["settings"]
    assert diag["raw_probes"]["getModel"]["net_mac"] == REDACTED
    assert diag["raw_probes"]["getModel"]["duuid"] == REDACTED
    assert diag["raw_probes"]["getModel"]["model"] == "DMP-A8 Gen 2"
    assert isinstance(diag["raw_probes"]["getKnobSettingOption"], dict)
    assert HOST not in str(diag)


async def test_diagnostics_handles_failing_raw_probes_gracefully(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An offline streamer still produces diagnostics with error markers."""
    prime_device(aioclient_mock)
    entry = await setup_integration(hass)

    aioclient_mock.clear_requests()
    prime_device(
        aioclient_mock,
        {
            GET_MODEL: {"exc": aiohttp.ClientError("unreachable")},
            GET_KNOB_OPTION: {"exc": aiohttp.ClientError("unreachable")},
        },
    )

    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert "error" in diag["raw_probes"]["getModel"]
    assert "error" in diag["raw_probes"]["getKnobSettingOption"]
    assert HOST not in str(diag)
