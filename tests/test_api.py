"""Client tests through the single mocked HTTP seam (aioclient_mock)."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.eversolo.api import (
    EversoloApiClient,
    EversoloApiClientCommunicationError,
    EversoloApiClientError,
)
from custom_components.eversolo.data import (
    EversoloProcessing,
    EversoloVisualizationMode,
)

from .helpers import BASE_URL, HOST, PORT, fixture_json


def _client(hass: HomeAssistant) -> EversoloApiClient:
    return EversoloApiClient(HOST, PORT, async_get_clientsession(hass))


async def test_seam_getmodel_typed_parse(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Priming the mock with real getModel yields a typed device (seam works)."""
    aioclient_mock.get(
        f"{BASE_URL}/ControlCenter/getModel", json=fixture_json("getmodel.json")
    )

    device = await _client(hass).async_read_device()

    assert device.model == "DMP-A8 Gen 2"
    assert device.net_mac == "aa:bb:cc:00:00:01"
    assert device.firmware == "v1.1.50"


async def test_seam_getstate_typed_parse(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """GetState parses into a typed EversoloData through the transport."""
    aioclient_mock.get(
        f"{BASE_URL}/ZidooMusicControl/v2/getState",
        json=fixture_json("getstate_spotify_disc_loaded.json"),
    )

    data = await _client(hass).async_read_state()

    # is_cd still honestly answers "is a disc loaded" — the disc really is in
    # the tray in this capture (#01/#02). ``title`` is the audible source,
    # which ``playType`` (6, streaming) says is Spotify Connect, not the disc.
    assert data.playback.is_cd is True
    assert data.playback.title == "Brother, Do You Know the Road?"
    assert data.volume.current == 127
    assert data.device.model == "DMP-A8 Gen 2"


async def test_cover_url_carries_the_params_getimage_requires(
    hass: HomeAssistant,
) -> None:
    """#22 F4: ``id``+``target`` alone 806s; ``musicType``+``type=4`` fixes it.

    Recovered from the control app's own ``MusicImageLoader.music()`` and
    live-verified against the A8 (see ``api.py``'s docstring for both).
    """
    url = _client(hass).create_image_url_by_song_id(128670077, 4)

    assert url == (
        f"{BASE_URL}/ZidooMusicControl/v2/getImage"
        "?id=128670077&musicType=4&type=4&target=16"
    )


async def test_cover_url_for_an_album_uses_type_1_not_type_4(
    hass: HomeAssistant,
) -> None:
    """``musicType=2`` (album) 806s under ``type=4`` — needs ``type=1`` instead.

    Live-verified against the A8 while chasing #47's browse_media thumbnails
    showing blank for every album; ``type=4`` only works for a song-shaped id
    (track, disc).
    """
    url = _client(hass).create_image_url_by_song_id(469, 2)

    assert url == (
        f"{BASE_URL}/ZidooMusicControl/v2/getImage?id=469&musicType=2&type=1&target=16"
    )


async def test_cover_url_defaults_a_missing_music_type_to_zero(
    hass: HomeAssistant,
) -> None:
    """A song whose ``playingMusic.type`` was never reported still gets a URL."""
    url = _client(hass).create_image_url_by_song_id(123, None)

    assert "musicType=0" in url


async def test_seam_profile_from_real_captures(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """One profile read yields identity and capabilities from five endpoints.

    Plus the DSP/EQ slice of the caller's own ``getState``, which is the only
    place those two gates are reported.
    """
    aioclient_mock.get(
        f"{BASE_URL}/SystemSettings/getSystemSettings",
        json=fixture_json("getsystemsettings.json"),
    )
    aioclient_mock.get(
        f"{BASE_URL}/ControlCenter/getModel", json=fixture_json("getmodel.json")
    )
    aioclient_mock.get(
        f"{BASE_URL}/SystemSettings/displaySettings/getKnobSettingOption",
        json=fixture_json("getknobsettingoption.json"),
    )
    aioclient_mock.get(
        f"{BASE_URL}/ZidooMusicControl/v2/getInputAndOutputList",
        json=fixture_json("getinputandoutputlist.json"),
    )
    aioclient_mock.get(
        f"{BASE_URL}/ZidooMusicControl/v2/getPowerOption",
        json=fixture_json("getpoweroption.json"),
    )

    profile = await _client(hass).async_read_profile(
        EversoloProcessing.from_state(fixture_json("getstate_spotify_disc_loaded.json"))
    )

    assert profile.device.model == "DMP-A8 Gen 2"
    assert profile.capabilities.has_cd is True
    assert profile.capabilities.has_analog_panel is True
    assert profile.capabilities.has_knob is False
    assert profile.capabilities.has_knob_color is False
    assert profile.capabilities.has_dsp is True
    assert profile.capabilities.has_eq is False
    # Routing is gated on the socket list, which is not in the settings tree.
    assert profile.capabilities.has_output_routing is True
    # The power menu offers a ``screen`` tag, so the unit has a screen.
    assert profile.capabilities.has_screen_power is True


async def test_a_written_value_is_appended_to_the_url_the_device_gave(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The setter arrives complete up to its trailing ``?index=``."""
    setter = "/SystemSettings/audioSettings/xlrOutputOption/setPcmFilter?index="
    aioclient_mock.get(f"{BASE_URL}{setter}", text='{"status":200}')

    await _client(hass).async_write_setting(setter, 4)

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert url.path.endswith("/setPcmFilter")
    assert dict(url.query) == {"index": "4"}


async def test_the_screen_toggle_is_a_power_option_not_a_key_press(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Blanking the screen is ``setPowerOption`` with the tag the menu listed.

    An earlier design sent ``sendkey?key=Key.Screen.ON``; the app never does
    that.
    """
    path = "/ZidooMusicControl/v2/setPowerOption"
    aioclient_mock.get(f"{BASE_URL}{path}", text='{"status":200}')

    await _client(hass).async_toggle_screen()

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert url.path == path
    assert dict(url.query) == {"tag": "screen"}


async def test_changing_the_visualization_reports_what_it_did(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``changVUDisplay`` answers with both flags, whichever one was toggled.

    That reply is the only prompt reading of the front screen there is —
    ``getState`` carries the same pair, but only on the next poll.
    """
    path = "/ZidooMusicControl/v2/changVUDisplay"
    aioclient_mock.get(
        f"{BASE_URL}{path}",
        text='{"status":200,"vuDisplayMode":0,"spDisplayMode":1}',
    )

    visualization = await _client(hass).async_change_visualization(1)

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert url.path == path
    assert dict(url.query) == {"openType": "1"}
    assert visualization.mode is EversoloVisualizationMode.SPECTRUM


async def test_knob_colour_keeps_its_own_fixed_setter(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """No knob-bearing unit has been captured, so this path is not list-driven.

    Only the A6 has a knob, so nothing here can show whether
    ``getKnobLightColorList`` carries a ``url``. Until one does, the write goes
    to a fixed endpoint instead.
    """
    path = "/SystemSettings/displaySettings/setKnobLightColor"
    aioclient_mock.get(f"{BASE_URL}{path}", text='{"status":200}')

    await _client(hass).async_set_knob_color(2)

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert url.path == path
    assert dict(url.query) == {"index": "2"}


async def test_seam_communication_error_is_typed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A transport failure raises the typed comms error, not a bare exception."""
    aioclient_mock.get(
        f"{BASE_URL}/ControlCenter/getModel", exc=aiohttp.ClientError("boom")
    )

    with pytest.raises(EversoloApiClientCommunicationError):
        await _client(hass).async_read_device()


async def test_seam_malformed_json_is_comms_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A truncated/HTML body is a comms fault, not an unhandled exception."""
    aioclient_mock.get(
        f"{BASE_URL}/ControlCenter/getModel", text="<html>502 Bad Gateway</html>"
    )

    with pytest.raises(EversoloApiClientCommunicationError):
        await _client(hass).async_read_device()


async def test_a_missing_power_menu_does_not_cost_the_profile(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The power menu gates one switch; the other four reads gate everything.

    A firmware that does not serve it must still yield capabilities, or the
    device would get no gated entity of any platform, ever.
    """
    for path, fixture in (
        ("/SystemSettings/getSystemSettings", "getsystemsettings.json"),
        ("/ControlCenter/getModel", "getmodel.json"),
        (
            "/SystemSettings/displaySettings/getKnobSettingOption",
            "getknobsettingoption.json",
        ),
        ("/ZidooMusicControl/v2/getInputAndOutputList", "getinputandoutputlist.json"),
    ):
        aioclient_mock.get(f"{BASE_URL}{path}", json=fixture_json(fixture))
    aioclient_mock.get(
        f"{BASE_URL}/ZidooMusicControl/v2/getPowerOption",
        exc=aiohttp.ClientError("no such endpoint"),
    )

    profile = await _client(hass).async_read_profile(
        EversoloProcessing.from_state(fixture_json("getstate_spotify_disc_loaded.json"))
    )

    assert profile.device.model == "DMP-A8 Gen 2"
    assert profile.capabilities.has_cd is True
    # Only the one capability the power menu answers for is lost.
    assert profile.capabilities.has_screen_power is False


async def test_seam_getcdlist_top_level_array_parse(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``_read`` decodes a top-level JSON array, not just an object (#60).

    ``getCDList`` answers with ``[...]`` rather than ``{...}`` — the one shape
    that used to go through the now-removed ``_read_list``. This is the direct
    seam test for that path now that both methods are one.
    """
    aioclient_mock.get(
        f"{BASE_URL}/ZidooMusicControl/v2/getCDList",
        json=fixture_json("getcdlist.json"),
    )

    discs = await _client(hass).async_get_cd_list()

    assert discs == [
        {
            "info": {
                "cdInfoFrom": "MBID",
                "discID": "rwsqcJuch3BaF1._qP.Xblult70-",
                "id": 1523763174,
                "name": "Circoloco @ DC10 Ibiza",
                "date": "2006",
                "url": "/dev/block/sr0",
                "type": 0,
            },
            "musics": [],
        }
    ]


async def test_seam_getcdlist_empty_tray_yields_empty_list(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An empty tray answers ``[]``, not an error — still an array shape."""
    aioclient_mock.get(
        f"{BASE_URL}/ZidooMusicControl/v2/getCDList",
        json=fixture_json("getcdlist_empty.json"),
    )

    discs = await _client(hass).async_get_cd_list()

    assert discs == []


async def test_start_cast_session_returns_the_handshake_payload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The handshake GET decodes straight to a dict — :mod:`.cast_session` parses it further."""
    handshake = {
        "status": 200,
        "port": 7007,
        "deviceWidth": 1600,
        "deviceHeight": 600,
        "videoWidth": 960,
        "videoHeight": 360,
        "isRotated": False,
        "ip": "192.168.0.63",
        "isShowMenu": True,
    }
    aioclient_mock.get(f"{BASE_URL}/ZidooControlCenter/setcastmode", json=handshake)

    payload = await _client(hass).async_start_cast_session()

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert dict(url.query) == {"mode": "1", "version": "1"}
    assert payload == handshake


async def test_stop_cast_session_carries_the_allocated_port(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Teardown sends back the exact port the handshake allocated, not a fixed one."""
    path = "/ZidooControlCenter/setcastmode"
    aioclient_mock.get(f"{BASE_URL}{path}", text='{"status":200}')

    await _client(hass).async_stop_cast_session(7007)

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert url.path == path
    assert dict(url.query) == {"mode": "0", "port": "7007"}


async def test_send_key_hits_the_remote_control_endpoint(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``send_key`` rides the volume steps' own endpoint, with the key in the query (#41)."""
    path = "/ZidooControlCenter/RemoteControl/sendkey"
    aioclient_mock.get(f"{BASE_URL}{path}", text='{"status":200}')

    await _client(hass).async_send_key("Key.Home")

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert url.path == path
    assert dict(url.query) == {"key": "Key.Home"}


async def test_send_key_url_quotes_the_key_value(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A slash-bearing key value stays one query parameter and never reaches the path (#41).

    yarl re-encodes ``%2F`` as ``/`` inside a query string, so the raw wire form is
    not observable through this seam; what is observable is that the value arrived
    as a single ``key`` parameter on the sendkey path, not as URL structure.
    """
    path = "/ZidooControlCenter/RemoteControl/sendkey"
    aioclient_mock.get(f"{BASE_URL}{path}", text='{"status":200}')

    await _client(hass).async_send_key("Key.Weird/Name")

    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert url.path == path
    assert dict(url.query) == {"key": "Key.Weird/Name"}


@pytest.mark.parametrize(
    "bad_setter",
    ["@evil.com/set?index=", "//evil.com/set?index=", "http://evil.com/set?index="],
)
async def test_write_setting_rejects_non_relative_paths(
    hass: HomeAssistant, bad_setter: str
) -> None:
    """Device-supplied setter URLs must be root-relative paths, never authority redirects."""
    with pytest.raises(EversoloApiClientError, match="Invalid device API path"):
        await _client(hass).async_write_setting(bad_setter, 1)


@pytest.mark.parametrize(
    "bad_path",
    ["@evil.com/img.png", "//evil.com/img.png", "http://evil.com/img.png"],
)
async def test_create_image_url_by_path_rejects_non_relative_paths(
    hass: HomeAssistant, bad_path: str
) -> None:
    """Malformed or redirecting image paths degrade to None instead of redirecting."""
    assert _client(hass).create_image_url_by_path(bad_path) is None


async def test_set_input_and_output_quote_tag_values(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Input/output tags are URL-quoted so special characters stay in the query."""
    input_path = "/ZidooMusicControl/v2/setInputList"
    output_path = "/ZidooMusicControl/v2/setOutInputList"
    aioclient_mock.get(f"{BASE_URL}{input_path}", text='{"status":200}')
    aioclient_mock.get(f"{BASE_URL}{output_path}", text='{"status":200}')

    await _client(hass).async_set_input(1, "XMOS&evil=1")
    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert dict(url.query) == {"tag": "XMOS&evil=1", "index": "1"}

    await _client(hass).async_set_output(2, "XLR&evil=1")
    _, url, *_ = aioclient_mock.mock_calls[-1]
    assert dict(url.query) == {"tag": "XLR&evil=1", "index": "2"}


# ------------------------------------------------------------------
# Audit round (#43): transport and URL-boundary hardening.
# ------------------------------------------------------------------


@pytest.mark.parametrize("status", [301, 302, 307])
async def test_a_redirect_from_the_device_is_refused_not_followed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    """A spoofed device must not send HA's shared session to a second URL (audit).

    The root-relative path validation on ``_url`` constrains only the first
    hop; anything answering with a redirect is a comms error instead.
    """
    aioclient_mock.get(
        f"{BASE_URL}/ZidooMusicControl/v2/getState",
        status=status,
        headers={"Location": "http://10.0.0.1/internal"},
    )

    with pytest.raises(
        EversoloApiClientCommunicationError, match="Unexpected redirect"
    ):
        await _client(hass).async_read_state()


async def test_screensaver_write_rejects_a_non_numeric_index(
    hass: HomeAssistant,
) -> None:
    """The keep-alive index rides device JSON; a hostile string must not inject query params (audit)."""
    with pytest.raises(EversoloApiClientError, match="Invalid screensaver index"):
        await _client(hass).async_set_screensaver_time("3&tag=x")


@pytest.mark.parametrize("bad_id", [None, "", "1&target=9", "9;x", "abc", {}, []])
async def test_a_non_numeric_song_id_yields_no_image_url(
    hass: HomeAssistant, bad_id: object
) -> None:
    """Browse ids come off device JSON; a malformed one returns None, not an injectable URL."""
    assert _client(hass).create_image_url_by_song_id(bad_id, 1) is None


async def test_a_numeric_string_song_id_still_builds_the_url(
    hass: HomeAssistant,
) -> None:
    """Numeric strings keep working — the coercion accepts them, as data.py does."""
    url = _client(hass).create_image_url_by_song_id("123", None)
    assert url is not None
    assert "id=123" in url
    assert "musicType=0" in url
