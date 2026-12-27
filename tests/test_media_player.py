"""Media player tests: now-playing, transport, volume — against real captures."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import aiohttp
import pytest
import voluptuous as vol
from homeassistant.components.media_player import (
    ATTR_INPUT_SOURCE,
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MEDIA_CONTENT_TYPE,
    ATTR_MEDIA_ENQUEUE,
    ATTR_MEDIA_REPEAT,
    ATTR_MEDIA_SEEK_POSITION,
    ATTR_MEDIA_SHUFFLE,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    DOMAIN as MEDIA_PLAYER_DOMAIN,
    SERVICE_CLEAR_PLAYLIST,
    SERVICE_PLAY_MEDIA,
    SERVICE_REPEAT_SET,
    SERVICE_SELECT_SOURCE,
    SERVICE_SHUFFLE_SET,
    MediaPlayerDeviceClass,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    RepeatMode,
    SearchMediaQuery,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_MEDIA_NEXT_TRACK,
    SERVICE_MEDIA_PAUSE,
    SERVICE_MEDIA_PLAY_PAUSE,
    SERVICE_MEDIA_PREVIOUS_TRACK,
    SERVICE_MEDIA_SEEK,
    SERVICE_TURN_OFF,
    SERVICE_VOLUME_DOWN,
    SERVICE_VOLUME_UP,
    SERVICE_TURN_ON,
    SERVICE_VOLUME_MUTE,
    SERVICE_VOLUME_SET,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.eversolo import wake_on_lan
from custom_components.eversolo.media_player import SERVICE_SEND_KEY
from custom_components.eversolo.const import (
    CD_SOURCE,
    DEFAULT_CD_IMAGE_URL_PATH,
    DOMAIN,
    SETTING_TAG_CD_AUTO_PLAY,
    WAKE_ON_LAN_PORTS,
)

from .helpers import (
    ADD_LOCAL_SONGS_TO_QUEUE,
    BASE_URL,
    GET_CD_LIST,
    GET_INPUT_OUTPUT,
    GET_MODEL,
    GET_STATE,
    GET_SYSTEM_SETTINGS,
    PLAY_CD_MUSIC,
    REMOVE_ALL_PLAY_QUEUE,
    SEARCH_MUSIC,
    SENDKEY,
    SET_INPUT,
    SET_POWER_OPTION,
    UNIQUE_ID,
    advance_cycles,
    answers_with,
    calls_to,
    entity_id_for,
    entity_object,
    fixture_json,
    prime_device,
    query_of,
    records_writes,
    settings_without,
    setup_integration,
)

PLAY_OR_PAUSE = "/ZidooMusicControl/v2/playOrPause"
PLAY_NEXT = "/ZidooMusicControl/v2/playNext"
PLAY_LAST = "/ZidooMusicControl/v2/playLast"
SEEK_TO = "/ZidooMusicControl/v2/seekTo"
SET_LOOP_MODE = "/ZidooMusicControl/v2/setLoopMode"
SET_VOLUME = "/ZidooMusicControl/v2/setDevicesVolume"
SET_MUTE = "/ZidooMusicControl/v2/setMuteVolume"

TRANSPORT_FEATURES = (
    MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
    | MediaPlayerEntityFeature.SEEK
)


def _streaming() -> dict:
    """Override the seam to put the device on a streaming (non-CD) track."""
    return {GET_STATE: {"json": fixture_json("getstate_streaming.json")}}


def _cd() -> dict:
    """Override the seam with a genuine disc actually playing (playType 5)."""
    return {GET_STATE: {"json": fixture_json("getstate_cd.json")}}


def _bluetooth() -> dict:
    """Override the seam with a Bluetooth track actually playing (playType 4)."""
    return {GET_STATE: {"json": fixture_json("getstate_bluetooth.json")}}


def _local_file() -> dict:
    """Override the seam with a local library FLAC playing (playType 5, no disc)."""
    return {GET_STATE: {"json": fixture_json("getstate_local_file.json")}}


async def _player(
    hass: HomeAssistant, aioclient_mock, overrides=None, options=None
) -> str:
    """Set the integration up and return the media_player's entity_id."""
    prime_device(aioclient_mock, overrides)
    await setup_integration(hass, options=options)
    return entity_id_for(hass, "_media_player")


async def _call(hass: HomeAssistant, service: str, entity_id: str, **data) -> None:
    """Invoke a media_player service the way an automation would."""
    await hass.services.async_call(
        MEDIA_PLAYER_DOMAIN,
        service,
        {ATTR_ENTITY_ID: entity_id, **data},
        blocking=True,
    )


async def test_now_playing_reflects_the_captured_state(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The player is a receiver showing the track, art and volume it was given."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    state = hass.states.get(entity_id)
    assert state.state == MediaPlayerState.PLAYING
    assert state.attributes["device_class"] == MediaPlayerDeviceClass.RECEIVER
    assert state.attributes["media_title"] == "Brother, Do You Know the Road?"
    assert state.attributes["media_artist"] == "Hiss Golden Messenger"
    assert state.attributes["media_album_name"] == "Brother, Do You Know the Road?"
    assert state.attributes["media_duration"] == 369686 / 1000
    assert state.attributes["media_position"] == 159301 / 1000
    assert state.attributes["media_position_updated_at"] is not None
    # Art the device already publishes as an absolute URL is passed straight on.
    assert entity_object(hass, entity_id).media_image_url.startswith(
        "https://i.scdn.co"
    )
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 127 / 200
    assert state.attributes[ATTR_MEDIA_VOLUME_MUTED] is False
    assert state.attributes[ATTR_SUPPORTED_FEATURES] & TRANSPORT_FEATURES == (
        TRANSPORT_FEATURES
    )


async def test_spotify_is_shown_despite_a_disc_in_the_tray(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#02, the reported defect: a disc in the tray must not shadow Spotify.

    The default fixture has Spotify Connect audible (``playType`` 6) with a
    disc still sitting in the tray — ``extension == "cd"`` was always a proxy
    for what is playing, and it lied here. ``playType`` is the real rule.
    """
    entity_id = await _player(hass, aioclient_mock)

    state = hass.states.get(entity_id)
    assert state.attributes["media_title"] == "Brother, Do You Know the Road?"
    assert state.attributes["media_artist"] == "Hiss Golden Messenger"
    # Spotify's own cover, already in hand — not the disc's, and not fetched
    # by the disc's song id either.
    assert entity_object(hass, entity_id).media_image_url == (
        "https://i.scdn.co/image/ab67616d0000b2733c02bee9dcd95c0a58e2989e"
    )


async def test_a_genuine_disc_shows_its_own_track(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The CD capture (``playType`` 5) surfaces the disc's own track."""
    entity_id = await _player(hass, aioclient_mock, _cd())

    state = hass.states.get(entity_id)
    assert state.attributes["media_title"] == "Ich bin ein Ausländer"
    assert state.attributes["media_artist"] == "Pop Will Eat Itself"


async def test_play_state_comes_from_playstatus_not_top_level_state(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Top-level ``state:3`` is stale; ``playStatus`` is what the player trusts."""
    stopped = fixture_json("getstate_streaming.json")
    stopped["state"] = 3
    stopped["everSoloPlayInfo"]["playStatus"] = 0

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": stopped}})

    assert hass.states.get(entity_id).state == MediaPlayerState.PAUSED


async def test_nothing_loaded_reads_as_idle(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A reachable device with no media is idle, not paused on nothing."""
    empty = fixture_json("getstate_streaming.json")
    empty["playingMusic"] = {}
    empty["duration"] = 0
    empty["everSoloPlayInfo"] |= {
        "playStatus": 0,
        "duration": 0,
        "everSoloPlayAudioInfo": {},
    }

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": empty}})

    assert hass.states.get(entity_id).state == MediaPlayerState.IDLE


async def test_pause_commands_the_device_and_updates_optimistically(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer
) -> None:
    """Pausing issues playOrPause, shows paused at once, then the poll confirms."""
    entity_id = await _player(hass, aioclient_mock, _streaming())
    polls = calls_to(aioclient_mock, GET_STATE)

    await _call(hass, SERVICE_MEDIA_PAUSE, entity_id)

    assert calls_to(aioclient_mock, PLAY_OR_PAUSE) == 1
    assert hass.states.get(entity_id).state == MediaPlayerState.PAUSED
    # Optimism is the point: no extra read was spent confirming it.
    assert calls_to(aioclient_mock, GET_STATE) == polls

    # The device catches up on its own schedule, and its word is final.
    paused = fixture_json("getstate_streaming.json")
    paused["everSoloPlayInfo"]["playStatus"] = 0
    aioclient_mock.clear_requests()
    prime_device(aioclient_mock, {GET_STATE: {"json": paused}})
    await advance_cycles(hass, freezer, 1)

    assert hass.states.get(entity_id).state == MediaPlayerState.PAUSED


async def test_a_poll_overrides_a_wrong_guess(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer
) -> None:
    """If the device ignored the command, the next read says so."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_MEDIA_PAUSE, entity_id)
    assert hass.states.get(entity_id).state == MediaPlayerState.PAUSED

    await advance_cycles(hass, freezer, 1)

    assert hass.states.get(entity_id).state == MediaPlayerState.PLAYING


async def test_track_skips_issue_the_expected_commands(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Next and previous map onto playNext/playLast and restart the seek bar."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_MEDIA_NEXT_TRACK, entity_id)

    assert calls_to(aioclient_mock, PLAY_NEXT) == 1
    assert hass.states.get(entity_id).attributes["media_position"] == 0

    await _call(hass, SERVICE_MEDIA_PREVIOUS_TRACK, entity_id)

    assert calls_to(aioclient_mock, PLAY_LAST) == 1


@pytest.mark.parametrize(
    ("loop_model", "shuffle", "repeat"),
    [
        (0, False, RepeatMode.ALL),
        (1, False, RepeatMode.ONE),
        (2, True, RepeatMode.OFF),
        (3, False, RepeatMode.OFF),
    ],
)
async def test_shuffle_and_repeat_read_from_loop_model(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    loop_model: int,
    shuffle: bool,
    repeat: RepeatMode,
) -> None:
    """Each ``loopModel`` value maps onto the read side of shuffle/repeat."""
    state = fixture_json("getstate_streaming.json")
    state["loopModel"] = loop_model

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    attrs = hass.states.get(entity_id).attributes
    assert attrs[ATTR_MEDIA_SHUFFLE] is shuffle
    assert attrs[ATTR_MEDIA_REPEAT] == repeat
    assert (
        attrs[ATTR_SUPPORTED_FEATURES]
        & (MediaPlayerEntityFeature.SHUFFLE_SET | MediaPlayerEntityFeature.REPEAT_SET)
    ) == (MediaPlayerEntityFeature.SHUFFLE_SET | MediaPlayerEntityFeature.REPEAT_SET)


async def test_shuffle_and_repeat_are_absent_without_the_gate(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``hasPlayMode: false`` withdraws both features, not just the writes."""
    state = fixture_json("getstate_streaming.json")
    state["hasPlayMode"] = False

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    attrs = hass.states.get(entity_id).attributes
    assert not (
        attrs[ATTR_SUPPORTED_FEATURES]
        & (MediaPlayerEntityFeature.SHUFFLE_SET | MediaPlayerEntityFeature.REPEAT_SET)
    )


async def test_repeat_set_writes_the_matching_loop_model(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``repeat_set`` writes ``loopModel`` and shows the outcome at once."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_REPEAT_SET, entity_id, **{ATTR_MEDIA_REPEAT: "all"})

    assert query_of(aioclient_mock, SET_LOOP_MODE) == {"loop": "0"}
    assert hass.states.get(entity_id).attributes[ATTR_MEDIA_REPEAT] == RepeatMode.ALL

    await _call(hass, SERVICE_REPEAT_SET, entity_id, **{ATTR_MEDIA_REPEAT: "one"})
    assert query_of(aioclient_mock, SET_LOOP_MODE) == {"loop": "1"}

    await _call(hass, SERVICE_REPEAT_SET, entity_id, **{ATTR_MEDIA_REPEAT: "off"})
    assert query_of(aioclient_mock, SET_LOOP_MODE) == {"loop": "3"}


async def test_shuffle_set_writes_the_matching_loop_model(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``shuffle_set(True)`` -> loopModel 2; ``shuffle_set(False)`` -> off.

    The off landing is the documented lossy asymmetry: there is no prior
    repeat mode to restore, since the device itself has no such state.
    """
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_SHUFFLE_SET, entity_id, **{ATTR_MEDIA_SHUFFLE: True})

    assert query_of(aioclient_mock, SET_LOOP_MODE) == {"loop": "2"}
    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_MEDIA_SHUFFLE] is True
    assert state.attributes[ATTR_MEDIA_REPEAT] == RepeatMode.OFF

    await _call(hass, SERVICE_SHUFFLE_SET, entity_id, **{ATTR_MEDIA_SHUFFLE: False})

    assert query_of(aioclient_mock, SET_LOOP_MODE) == {"loop": "3"}
    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_MEDIA_SHUFFLE] is False
    assert state.attributes[ATTR_MEDIA_REPEAT] == RepeatMode.OFF


async def test_seek_sends_milliseconds_and_moves_the_bar(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer
) -> None:
    """Seeking converts to the device's milliseconds and shows the new spot."""
    entity_id = await _player(hass, aioclient_mock, _streaming())
    stamped_at = hass.states.get(entity_id).attributes["media_position_updated_at"]
    freezer.tick(timedelta(seconds=1))

    await _call(hass, SERVICE_MEDIA_SEEK, entity_id, **{ATTR_MEDIA_SEEK_POSITION: 42})

    assert query_of(aioclient_mock, SEEK_TO) == {"time": "42000"}
    state = hass.states.get(entity_id)
    assert state.attributes["media_position"] == 42
    # The frontend extrapolates from the stamp, so the guess has to renew it.
    assert state.attributes["media_position_updated_at"] > stamped_at


async def test_volume_is_scaled_to_the_devices_range(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A half-volume request lands as 100 of the device's 0..200 steps."""
    entity_id = await _player(hass, aioclient_mock, _streaming())
    polls = calls_to(aioclient_mock, GET_STATE)

    await _call(hass, SERVICE_VOLUME_SET, entity_id, **{ATTR_MEDIA_VOLUME_LEVEL: 0.5})

    assert query_of(aioclient_mock, SET_VOLUME) == {"volume": "100"}
    assert hass.states.get(entity_id).attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.5
    assert calls_to(aioclient_mock, GET_STATE) == polls


async def test_mute_and_unmute_are_distinct_commands(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Mute and unmute must send opposite commands, not the same one twice."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_VOLUME_MUTE, entity_id, **{ATTR_MEDIA_VOLUME_MUTED: True})

    assert query_of(aioclient_mock, SET_MUTE) == {"isMute": "1"}
    assert hass.states.get(entity_id).attributes[ATTR_MEDIA_VOLUME_MUTED] is True

    await _call(
        hass, SERVICE_VOLUME_MUTE, entity_id, **{ATTR_MEDIA_VOLUME_MUTED: False}
    )

    assert query_of(aioclient_mock, SET_MUTE) == {"isMute": "0"}
    assert hass.states.get(entity_id).attributes[ATTR_MEDIA_VOLUME_MUTED] is False


async def test_transport_is_inert_on_the_tv_input(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """On eARC the device drives nothing: controls disappear, calls do nothing."""
    entity_id = await _player(
        hass,
        aioclient_mock,
        {GET_STATE: {"json": fixture_json("getstate_earc.json")}},
    )

    state = hass.states.get(entity_id)
    assert state.state != STATE_UNAVAILABLE
    assert not state.attributes[ATTR_SUPPORTED_FEATURES] & TRANSPORT_FEATURES
    # Not "paused on the disc": nothing here would resume it.
    assert state.state == MediaPlayerState.IDLE

    # Anything that reaches the entity anyway is a no-op, not an error.
    player = entity_object(hass, entity_id)
    await player.async_media_play()
    await player.async_media_pause()
    await player.async_media_next_track()
    await player.async_media_previous_track()
    await player.async_media_seek(30)

    assert calls_to(aioclient_mock, PLAY_OR_PAUSE) == 0
    assert calls_to(aioclient_mock, PLAY_NEXT) == 0
    assert calls_to(aioclient_mock, PLAY_LAST) == 0
    assert calls_to(aioclient_mock, SEEK_TO) == 0


async def test_a_boot_capable_player_reads_off_rather_than_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The A8 reports ``ableRemoteBoot``, so losing getState reads as off.

    Unavailable would make ``turn_on`` undispatchable in exactly the state it
    exists for. Accepted cost, stated in ``media_player.py``: this makes a
    network fault and a powered-down unit indistinguishable from the entity's
    state alone.
    """
    prime_device(aioclient_mock, _streaming())
    entry = await setup_integration(hass)
    entity_id = entity_id_for(hass, "_media_player")
    assert hass.states.get(entity_id).state != STATE_UNAVAILABLE

    aioclient_mock.clear_requests()
    prime_device(aioclient_mock, {GET_STATE: {"exc": aiohttp.ClientError("offline")}})
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == MediaPlayerState.OFF


async def test_a_player_that_cannot_be_woken_still_goes_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Without ``ableRemoteBoot``, ``turn_on`` could do nothing anyway.

    So honest unavailability — the plain live-tier-outage rule — is kept.
    """
    model = fixture_json("getmodel.json")
    model["ableRemoteBoot"] = False
    prime_device(aioclient_mock, _streaming() | {GET_MODEL: {"json": model}})
    entry = await setup_integration(hass)
    entity_id = entity_id_for(hass, "_media_player")
    assert hass.states.get(entity_id).state != STATE_UNAVAILABLE

    aioclient_mock.clear_requests()
    prime_device(aioclient_mock, {GET_STATE: {"exc": aiohttp.ClientError("offline")}})
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE


async def test_a_unit_silent_since_setup_reads_off_rather_than_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A unit that was already off when Home Assistant started is off, not gone.

    Nothing has latched yet — no profile read, so no capabilities, so the
    boot-capable carve-out above cannot vouch for this unit — and the first
    refresh failed outright. Reading that silence as "unavailable" told the
    user their player had vanished, when the state its user left it in is
    off. The config flow proved a unit lives at this host; the wake controls
    stay gated on the profile read, so nothing is offered to a unit that has
    never said it accepts them.
    """
    prime_device(aioclient_mock, {GET_STATE: {"exc": aiohttp.ClientError("offline")}})
    entry = await setup_integration(hass)
    entity_id = entity_id_for(hass, "_media_player")

    assert hass.states.get(entity_id).state != STATE_UNAVAILABLE
    assert hass.states.get(entity_id).state == MediaPlayerState.OFF

    # It stays off for as long as the silence lasts — not unavailable.
    aioclient_mock.clear_requests()
    prime_device(aioclient_mock, {GET_STATE: {"exc": aiohttp.ClientError("offline")}})
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == MediaPlayerState.OFF


async def test_source_list_is_the_hardware_inputs_plus_the_synthetic_cd(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The CD is not an input, but the user picks it like one."""
    entity_id = await _player(hass, aioclient_mock)

    assert hass.states.get(entity_id).attributes["source_list"] == [
        "Internal player",
        "Bluetooth In",
        "Record Player",
        "TV",
        CD_SOURCE,
    ]


async def test_a_genuine_disc_reads_back_as_the_cd_source(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """With the disc actually playing (``playType`` 5), the source is the CD."""
    entity_id = await _player(hass, aioclient_mock, _cd())

    assert hass.states.get(entity_id).attributes["source"] == CD_SOURCE


async def test_a_disc_in_the_tray_is_not_the_source_while_spotify_plays(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#03, the reported defect: a disc merely sitting in the tray isn't the source.

    The default fixture has a disc loaded but Spotify Connect audible
    (``playType`` 6) through the same internal-player input — the source
    must follow ``playType``, the same rule ``media_title`` etc. already
    follow (#02), not ``is_cd``.
    """
    entity_id = await _player(hass, aioclient_mock)

    assert hass.states.get(entity_id).attributes["source"] == "Internal player"


async def test_without_a_disc_the_source_is_the_input_name(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """No disc means the plain input name, not a phantom CD."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    assert hass.states.get(entity_id).attributes["source"] == "Internal player"


async def test_a_local_file_on_the_internal_player_is_not_the_cd_source(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#35: ``playType == 5`` alone is not "CD" — it is also true for local files.

    ``getstate_local_file.json`` is a real capture of a library FLAC playing on
    the internal player with no disc involved (``playType: 5``,
    ``extension: "flac"``) — the same ``playType`` a genuine disc reports. The
    source must follow ``extension == "cd"`` too, not ``playType`` alone.
    """
    entity_id = await _player(hass, aioclient_mock, _local_file())

    assert hass.states.get(entity_id).attributes["source"] == "Internal player"


async def test_a_disc_is_not_the_source_while_the_tv_input_is_live(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The unit still reports the disc on eARC — but the TV is what is playing."""
    on_the_tv = fixture_json("getinputandoutputlist.json")
    on_the_tv["inputIndex"] = 3

    entity_id = await _player(
        hass,
        aioclient_mock,
        {
            GET_STATE: {"json": fixture_json("getstate_earc.json")},
            GET_INPUT_OUTPUT: {"json": on_the_tv},
        },
    )

    assert hass.states.get(entity_id).attributes["source"] == "TV"


async def test_now_playing_does_not_show_the_disc_while_the_tv_input_is_live(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#22: title/artist must not describe the disc when the TV is what plays.

    The same disagreement as the source test above — a disc left in the tray
    while eARC is the live input — but checking the now-playing fields the
    original #05 guard never covered.
    """
    on_the_tv = fixture_json("getinputandoutputlist.json")
    on_the_tv["inputIndex"] = 3

    entity_id = await _player(
        hass,
        aioclient_mock,
        {
            GET_STATE: {"json": fixture_json("getstate_earc.json")},
            GET_INPUT_OUTPUT: {"json": on_the_tv},
        },
    )

    state = hass.states.get(entity_id)
    assert state.attributes.get("media_title") is None
    assert state.attributes.get("media_artist") is None
    assert entity_object(hass, entity_id).media_image_url is None


async def test_the_discs_cover_url_carries_the_params_the_device_needs(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#22 F4: ``getImage`` 806s without ``musicType``/``type`` — both must be sent.

    Only a genuine disc (``playType`` 5) takes this path at all now (#02) — a
    disc merely sitting in the tray while something else plays has no song id
    to fetch by, since it is not what's audible.
    """
    entity_id = await _player(hass, aioclient_mock, _cd())

    url = entity_object(hass, entity_id).media_image_url
    assert url is not None
    assert "id=128670077" in url
    assert "musicType=4" in url
    assert "type=4" in url
    assert "target=16" in url


async def test_a_metadataless_disc_shows_the_bundled_default_cover(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#65: a disc with no discovered title/artist/album gets a real image.

    The song-id lookup has nothing to key off in this case (no cover to
    return), so it must not even be attempted — only the bundled default is.
    """
    state = fixture_json("getstate_cd.json")
    state["playingMusic"]["title"] = ""
    state["playingMusic"]["artist"] = ""
    state["playingMusic"]["album"] = ""

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    assert entity_object(hass, entity_id).media_image_url == DEFAULT_CD_IMAGE_URL_PATH


async def test_a_disc_missing_only_some_metadata_still_uses_the_song_id_lookup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#65: any one of title/artist/album present means real metadata exists."""
    state = fixture_json("getstate_cd.json")
    state["playingMusic"]["artist"] = ""
    state["playingMusic"]["album"] = ""

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    url = entity_object(hass, entity_id).media_image_url
    assert url != DEFAULT_CD_IMAGE_URL_PATH
    assert "id=128670077" in url


async def test_a_stale_disc_in_the_tray_never_shows_the_default_cover(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#65: the default is gated on ``is_local_source`` too, same as ``source`` (#03).

    A disc merely sitting in the tray while something else plays must not be
    mistaken for a metadata-less disc actually being listened to.
    """
    entity_id = await _player(hass, aioclient_mock)

    url = entity_object(hass, entity_id).media_image_url
    assert url != DEFAULT_CD_IMAGE_URL_PATH


async def test_form_icon_is_a_last_resort_when_streaming_has_no_art(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#16: a streaming track with no cover falls back to its source badge.

    Cleared ``everSoloPlayInfo.icon`` by hand — every streaming capture on
    hand happens to carry real art — so ``art_url`` is genuinely absent and
    the fallback chain has to reach ``form_icon``.
    """
    state = fixture_json("getstate_streaming.json")
    state["everSoloPlayInfo"]["icon"] = ""

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    url = entity_object(hass, entity_id).media_image_url
    assert url == (
        f"{BASE_URL}/SystemSettings/getItemSettingIcon"
        "?iconName=musicplay_nav_spottfycnt_v2.png"
    )


async def test_selecting_cd_plays_the_loaded_disc(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#36: selecting CD must make the disc audible, not just switch input.

    ``playCDMusic`` switches the active input to the internal player by
    itself, so no ``setInputList`` call is needed or sent.
    """
    entity_id = await _player(
        hass,
        aioclient_mock,
        _streaming() | {GET_CD_LIST: {"json": fixture_json("getcdlist.json")}},
    )

    await _call(
        hass, SERVICE_SELECT_SOURCE, entity_id, **{ATTR_INPUT_SOURCE: CD_SOURCE}
    )

    assert query_of(aioclient_mock, PLAY_CD_MUSIC) == {
        "uri": "/dev/block/sr0",
        "index": "0",
    }
    assert calls_to(aioclient_mock, SET_INPUT) == 0
    assert hass.states.get(entity_id).attributes["source"] == CD_SOURCE


async def test_selecting_cd_with_no_disc_loaded_is_refused(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#36: an empty tray must not fire a call that would just as silently no-op.

    A wrong or absent ``uri`` answers ``{"status": 200}`` and does nothing, so
    the only safe move on an empty ``getCDList`` is to refuse before sending
    anything at all.
    """
    entity_id = await _player(
        hass,
        aioclient_mock,
        _streaming() | {GET_CD_LIST: {"json": fixture_json("getcdlist_empty.json")}},
    )

    with pytest.raises(ServiceValidationError):
        await _call(
            hass, SERVICE_SELECT_SOURCE, entity_id, **{ATTR_INPUT_SOURCE: CD_SOURCE}
        )

    assert calls_to(aioclient_mock, PLAY_CD_MUSIC) == 0
    assert calls_to(aioclient_mock, SET_INPUT) == 0


async def test_selecting_cd_with_a_malformed_disc_entry_is_refused(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """#59: a malformed-but-non-empty ``getCDList`` must not raise raw.

    ``getCDList`` is documented as unreliable — a non-empty entry missing
    ``info``/``url`` must raise the same clean "No disc is loaded" error as
    an empty list, not an unhandled exception.
    """
    entity_id = await _player(
        hass,
        aioclient_mock,
        _streaming()
        | {GET_CD_LIST: {"json": fixture_json("getcdlist_malformed.json")}},
    )

    with pytest.raises(ServiceValidationError):
        await _call(
            hass, SERVICE_SELECT_SOURCE, entity_id, **{ATTR_INPUT_SOURCE: CD_SOURCE}
        )

    assert calls_to(aioclient_mock, PLAY_CD_MUSIC) == 0
    assert calls_to(aioclient_mock, SET_INPUT) == 0


async def test_cd_source_stays_listed_with_no_disc_loaded(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The source list shape must not change under the user (#36).

    ``has_cd`` says the unit has a drive, not that a disc sits in it —
    ``source_list`` gates on the former alone, so an empty tray does not
    drop ``CD`` from the list.
    """
    entity_id = await _player(hass, aioclient_mock, _streaming())

    assert CD_SOURCE in hass.states.get(entity_id).attributes["source_list"]


async def test_selecting_an_input_sends_its_own_tag_and_index(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A renamed input is picked by its label and written by its tag.

    Driven against a device that actually switches, so the confirming read
    reports the new input rather than repeating the old one.
    """
    writes: list[dict[str, str]] = []
    live = fixture_json("getinputandoutputlist.json")

    def _accept(query: dict[str, str]) -> None:
        live["inputIndex"] = int(query["index"])

    prime_device(
        aioclient_mock,
        _streaming()
        | {
            GET_INPUT_OUTPUT: answers_with(lambda: live),
            SET_INPUT: records_writes(writes, _accept),
        },
    )
    await setup_integration(hass)
    entity_id = entity_id_for(hass, "_media_player")
    reads = calls_to(aioclient_mock, GET_INPUT_OUTPUT)

    await _call(
        hass, SERVICE_SELECT_SOURCE, entity_id, **{ATTR_INPUT_SOURCE: "Record Player"}
    )

    assert writes == [{"tag": "SPDIF", "index": "2"}]
    assert hass.states.get(entity_id).attributes["source"] == "Record Player"
    # Confirmed against the device rather than left on the guess.
    assert calls_to(aioclient_mock, GET_INPUT_OUTPUT) == reads + 1


async def test_the_new_source_shows_while_the_confirm_read_is_in_flight(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Re-reading the settings tier takes several round trips on a real unit.

    The guess is what the card shows for that whole stretch, so it has to be
    there — even though the device's own answer replaces it a moment later.
    """
    entity_id = await _player(hass, aioclient_mock, _streaming())
    coordinator = entity_object(hass, entity_id).coordinator
    confirming = coordinator.async_refresh_settings
    shown: list[str] = []

    async def _watch(*args, **kwargs) -> None:
        shown.append(hass.states.get(entity_id).attributes["source"])
        await confirming(*args, **kwargs)

    with patch.object(coordinator, "async_refresh_settings", _watch):
        await _call(hass, SERVICE_SELECT_SOURCE, entity_id, **{ATTR_INPUT_SOURCE: "TV"})

    assert shown == ["TV"]
    # And the seam, which never actually switches, has the last word.
    assert hass.states.get(entity_id).attributes["source"] == "Internal player"


async def test_an_input_the_user_named_cd_stays_selectable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Inputs are renameable, so one can already be called CD — it wins."""
    renamed = fixture_json("getinputandoutputlist.json")
    renamed["inputData"][2]["name"] = CD_SOURCE  # SPDIF, the renameable one
    writes: list[dict[str, str]] = []
    prime_device(
        aioclient_mock,
        _streaming()
        | {
            GET_INPUT_OUTPUT: {"json": renamed},
            SET_INPUT: records_writes(writes),
        },
    )
    await setup_integration(hass)
    entity_id = entity_id_for(hass, "_media_player")

    sources = hass.states.get(entity_id).attributes["source_list"]
    assert sources.count(CD_SOURCE) == 1

    await _call(
        hass, SERVICE_SELECT_SOURCE, entity_id, **{ATTR_INPUT_SOURCE: CD_SOURCE}
    )

    # The user's input, not the synthetic source's internal player.
    assert writes == [{"tag": "SPDIF", "index": "2"}]


async def test_an_unknown_source_is_refused(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A source the device does not have is a mistake worth reporting."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    with pytest.raises(ServiceValidationError):
        await _call(
            hass, SERVICE_SELECT_SOURCE, entity_id, **{ATTR_INPUT_SOURCE: "Gramophone"}
        )

    assert calls_to(aioclient_mock, SET_INPUT) == 0


async def test_a_unit_without_a_cd_drive_is_offered_no_cd_source(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The synthetic source only exists where a disc could actually be put."""
    entity_id = await _player(
        hass,
        aioclient_mock,
        {GET_SYSTEM_SETTINGS: {"json": settings_without(SETTING_TAG_CD_AUTO_PLAY)}},
    )

    assert CD_SOURCE not in hass.states.get(entity_id).attributes["source_list"]
    # And the disc the capture still reports cannot masquerade as the source.
    assert hass.states.get(entity_id).attributes["source"] == "Internal player"


async def test_the_player_offers_power_control_matching_the_buttons(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``turn_on``/``turn_off`` mirror the Power On/Off buttons' own gates."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    features = hass.states.get(entity_id).attributes[ATTR_SUPPORTED_FEATURES]
    assert features & MediaPlayerEntityFeature.TURN_ON
    assert features & MediaPlayerEntityFeature.TURN_OFF


async def test_a_player_with_neither_power_flag_offers_no_power_control(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A unit that accepts neither command advertises neither feature."""
    model = fixture_json("getmodel.json")
    model["ableRemoteBoot"] = False
    model["ableRemoteShutdown"] = False
    entity_id = await _player(
        hass, aioclient_mock, _streaming() | {GET_MODEL: {"json": model}}
    )

    features = hass.states.get(entity_id).attributes[ATTR_SUPPORTED_FEATURES]
    assert not features & MediaPlayerEntityFeature.TURN_ON
    assert not features & MediaPlayerEntityFeature.TURN_OFF


async def test_browse_media_is_gated_on_has_play_queue(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``hasPlayQueue: true`` (the default fixture) advertises BROWSE_MEDIA (#47)."""
    entity_id = await _player(hass, aioclient_mock)

    features = hass.states.get(entity_id).attributes[ATTR_SUPPORTED_FEATURES]
    assert features & MediaPlayerEntityFeature.BROWSE_MEDIA


async def test_browse_media_is_absent_without_the_gate(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``hasPlayQueue: false`` withdraws the feature — ticket 14's real gate (#47)."""
    state = fixture_json("getstate_streaming.json")
    state["hasPlayQueue"] = False

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    features = hass.states.get(entity_id).attributes[ATTR_SUPPORTED_FEATURES]
    assert not features & MediaPlayerEntityFeature.BROWSE_MEDIA


async def test_play_media_is_gated_on_has_play_queue(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``PLAY_MEDIA``/``MEDIA_ENQUEUE``/``CLEAR_PLAYLIST`` share ``BROWSE_MEDIA``'s gate (#48)."""
    entity_id = await _player(hass, aioclient_mock)

    features = hass.states.get(entity_id).attributes[ATTR_SUPPORTED_FEATURES]
    assert features & MediaPlayerEntityFeature.PLAY_MEDIA
    assert features & MediaPlayerEntityFeature.MEDIA_ENQUEUE
    assert features & MediaPlayerEntityFeature.CLEAR_PLAYLIST
    assert features & MediaPlayerEntityFeature.SEARCH_MEDIA


async def test_search_media_unwraps_hits_into_track_nodes(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Each ``{"keyName", "result"}`` hit becomes the track wrapped in ``result`` (#49)."""
    prime_device(
        aioclient_mock, {SEARCH_MUSIC: {"json": fixture_json("searchmusicv2.json")}}
    )
    await setup_integration(hass)
    entity_id = entity_id_for(hass, "_media_player")
    player = entity_object(hass, entity_id)

    found = await player.async_search_media(SearchMediaQuery(search_query="radiohead"))

    assert query_of(aioclient_mock, SEARCH_MUSIC)["key"] == "radiohead"
    assert [item.title for item in found.result] == [
        "203-radiohead-lift",
        "Burn the Witch",
    ]
    assert found.result[1].media_content_id == "6111"
    assert found.result[1].media_content_type == MediaType.TRACK


async def test_search_media_with_no_hits_returns_no_results(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A query nothing matches answers ``total: 0``, not an error (#49)."""
    prime_device(
        aioclient_mock,
        {SEARCH_MUSIC: {"json": fixture_json("searchmusicv2_empty.json")}},
    )
    await setup_integration(hass)
    entity_id = entity_id_for(hass, "_media_player")
    player = entity_object(hass, entity_id)

    found = await player.async_search_media(
        SearchMediaQuery(search_query="nosuchtrack")
    )

    assert found.result == []


async def _play_media(
    hass: HomeAssistant,
    entity_id: str,
    media_type: str,
    media_id: str,
    enqueue: str | None = None,
) -> None:
    """Call the ``play_media`` service the way HA's media browser would."""
    data = {ATTR_MEDIA_CONTENT_TYPE: media_type, ATTR_MEDIA_CONTENT_ID: media_id}
    if enqueue is not None:
        data[ATTR_MEDIA_ENQUEUE] = enqueue
    await _call(hass, SERVICE_PLAY_MEDIA, entity_id, **data)


@pytest.mark.parametrize(
    ("media_type", "queue_type"),
    [(MediaType.TRACK, "0"), (MediaType.ALBUM, "1"), (MediaType.ARTIST, "2")],
)
async def test_play_media_clears_the_queue_and_plays_by_default(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    media_type: str,
    queue_type: str,
) -> None:
    """No ``enqueue`` means replace: clear the queue, then add-and-play (#48)."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _play_media(hass, entity_id, media_type, "469")

    assert calls_to(aioclient_mock, REMOVE_ALL_PLAY_QUEUE) == 1
    assert query_of(aioclient_mock, ADD_LOCAL_SONGS_TO_QUEUE) == {
        "id": "469",
        "type": queue_type,
        "playType": "3",
    }
    assert hass.states.get(entity_id).state == MediaPlayerState.PLAYING


@pytest.mark.parametrize(("enqueue", "play_type"), [("next", "1"), ("add", "2")])
async def test_play_media_enqueue_modes_do_not_clear_the_queue(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    enqueue: str,
    play_type: str,
) -> None:
    """``next``/``add`` insert without touching what's already queued (#48)."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _play_media(hass, entity_id, MediaType.TRACK, "6111", enqueue=enqueue)

    assert calls_to(aioclient_mock, REMOVE_ALL_PLAY_QUEUE) == 0
    assert query_of(aioclient_mock, ADD_LOCAL_SONGS_TO_QUEUE) == {
        "id": "6111",
        "type": "0",
        "playType": play_type,
    }


async def test_play_media_replace_also_clears_the_queue(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``enqueue: replace`` is handled the same as the default (#48)."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _play_media(hass, entity_id, MediaType.ALBUM, "469", enqueue="replace")

    assert calls_to(aioclient_mock, REMOVE_ALL_PLAY_QUEUE) == 1
    assert query_of(aioclient_mock, ADD_LOCAL_SONGS_TO_QUEUE)["playType"] == "3"


async def test_play_media_rejects_an_unsupported_content_type(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Only track/album/artist ids from the local library are playable (#48)."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    with pytest.raises(ServiceValidationError):
        await _play_media(hass, entity_id, MediaType.PLAYLIST, "1")

    assert calls_to(aioclient_mock, ADD_LOCAL_SONGS_TO_QUEUE) == 0


async def test_play_media_rejects_a_non_numeric_id(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A malformed id is refused cleanly, not sent on to the device (#48)."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    with pytest.raises(ServiceValidationError):
        await _play_media(hass, entity_id, MediaType.TRACK, "not-a-number")

    assert calls_to(aioclient_mock, ADD_LOCAL_SONGS_TO_QUEUE) == 0


async def test_clear_playlist_clears_the_queue(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``clear_playlist`` wires straight to ``removeAllPlayQueue`` (#48)."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_CLEAR_PLAYLIST, entity_id)

    assert calls_to(aioclient_mock, REMOVE_ALL_PLAY_QUEUE) == 1


async def test_turn_on_sends_a_magic_packet_and_no_http_command(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``turn_on`` is Wake-on-LAN — there is no HTTP power-on endpoint to call.

    Sent twice, see wake_on_lan.py's module docstring — a single send can
    silently miss the unit's post-power-off settling window.
    """
    calls: list[tuple[str, str, int]] = []
    monkeypatch.setattr(
        wake_on_lan.wakeonlan,
        "send_magic_packet",
        lambda mac, *, ip_address, port: calls.append((mac, ip_address, port)),
    )

    async def _no_op_sleep(_delay: float) -> None:
        pass

    monkeypatch.setattr(wake_on_lan.asyncio, "sleep", _no_op_sleep)
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_TURN_ON, entity_id)

    one_round = [(UNIQUE_ID, "192.168.0.255", port) for port in WAKE_ON_LAN_PORTS]
    assert calls == one_round + one_round


async def test_turn_off_sends_the_poweroff_command_and_updates_optimistically(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``turn_off`` is the same command the Power Off button sends."""
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await _call(hass, SERVICE_TURN_OFF, entity_id)

    assert query_of(aioclient_mock, SET_POWER_OPTION) == {"tag": "poweroff"}
    assert hass.states.get(entity_id).state == MediaPlayerState.OFF


async def test_send_key_service_sends_the_chosen_key(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """``eversolo.send_key`` goes to sendkey with exactly the key asked for (#41).

    Entity services register under the integration's own domain — the same
    namespace ``eversolo.tap_panel`` already lives in — targeted at the media
    player entity.
    """
    entity_id = await _player(hass, aioclient_mock, _streaming())

    await hass.services.async_call(
        DOMAIN,
        SERVICE_SEND_KEY,
        {ATTR_ENTITY_ID: entity_id, "key": "Key.Home"},
        blocking=True,
    )

    assert calls_to(aioclient_mock, SENDKEY) == 1
    assert query_of(aioclient_mock, SENDKEY) == {"key": "Key.Home"}


async def test_send_key_service_rejects_a_key_outside_the_offered_set(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Anything outside REMOTE_KEYS is refused before a request leaves HA (#41).

    ``Key.Power`` is the pointed choice: the power actions have their own
    confirmed endpoints, and the service must not grow a second path to them.
    The schema-level rejection surfaces as voluptuous's own error, not a
    service validation error — this is the schema, not a handler.
    """
    entity_id = await _player(hass, aioclient_mock, _streaming())

    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_KEY,
            {ATTR_ENTITY_ID: entity_id, "key": "Key.Power"},
            blocking=True,
        )

    assert calls_to(aioclient_mock, SENDKEY) == 0


async def test_send_key_service_fails_legibly_when_device_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A comms fault during ``eversolo.send_key`` surfaces as HomeAssistantError."""
    entity_id = await _player(
        hass,
        aioclient_mock,
        _streaming() | {SENDKEY: {"exc": aiohttp.ClientError("offline")}},
    )

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_KEY,
            {ATTR_ENTITY_ID: entity_id, "key": "Key.Home"},
            blocking=True,
        )


# ------------------------------------------------------------------
# Audit round (#43): device-controlled art URLs.
# ------------------------------------------------------------------


async def test_device_hosted_absolute_art_is_served_directly(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An absolute art URL pointing back at the device itself is returned as-is (audit)."""
    state = fixture_json("getstate_streaming.json")
    state["everSoloPlayInfo"]["icon"] = f"{BASE_URL}/data/cover.png"

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    assert (
        entity_object(hass, entity_id).media_image_url == f"{BASE_URL}/data/cover.png"
    )


async def test_art_pointing_somewhere_else_is_never_fetched(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A device-named absolute URL for a *different* host is not HA's fetch target (audit: SSRF)."""
    state = fixture_json("getstate_streaming.json")
    state["everSoloPlayInfo"]["icon"] = "http://10.9.9.9/admin/metadata"

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    url = entity_object(hass, entity_id).media_image_url
    assert url is None or not str(url).startswith("http://10.9.9.9")


async def test_art_prefix_lookalikes_are_not_absolute_urls(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The old ``startswith("http")`` matched ``"httpfoo"``; scheme parsing does not (audit)."""
    state = fixture_json("getstate_streaming.json")
    state["everSoloPlayInfo"]["icon"] = "httpfoo/bar.png"

    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    assert entity_object(hass, entity_id).media_image_url != "httpfoo/bar.png"


async def test_send_key_error_names_the_key_not_the_url(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A comms fault during send_key raises a message without the device URL (audit)."""
    entity_id = await _player(
        hass,
        aioclient_mock,
        _streaming() | {SENDKEY: {"exc": aiohttp.ClientError("offline")}},
    )

    with pytest.raises(
        HomeAssistantError, match="^Could not send key Key.Home to Eversolo$"
    ):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SEND_KEY,
            {ATTR_ENTITY_ID: entity_id, "key": "Key.Home"},
            blocking=True,
        )


# ------------------------------------------------------------------
# Roadmap round: the whole command surface wraps comms faults the way
# send_key already did — a clean HomeAssistantError, never the typed comms
# error with the device URL baked into it.
# ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("service", "payload", "endpoint"),
    [
        (SERVICE_VOLUME_SET, {ATTR_MEDIA_VOLUME_LEVEL: 0.5}, SET_VOLUME),
        (SERVICE_VOLUME_UP, {}, SENDKEY),
        (SERVICE_VOLUME_DOWN, {}, SENDKEY),
        (SERVICE_VOLUME_MUTE, {ATTR_MEDIA_VOLUME_MUTED: True}, SET_MUTE),
        (SERVICE_MEDIA_SEEK, {ATTR_MEDIA_SEEK_POSITION: 42}, SEEK_TO),
        (SERVICE_MEDIA_PLAY_PAUSE, {}, PLAY_OR_PAUSE),
        (SERVICE_MEDIA_NEXT_TRACK, {}, PLAY_NEXT),
        (SERVICE_MEDIA_PREVIOUS_TRACK, {}, PLAY_LAST),
        (SERVICE_TURN_OFF, {}, SET_POWER_OPTION),
    ],
)
async def test_a_comms_fault_on_any_command_reads_the_same_way(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    service: str,
    payload: dict,
    endpoint: str,
) -> None:
    """Every device command fails legibly, without leaking the device URL.

    The injected comms fault's own message carries the device URL, so a raw
    propagation would show it verbatim in the service-call error; the wrapped
    one must not.
    """
    entity_id = await _player(
        hass,
        aioclient_mock,
        _streaming() | {endpoint: {"exc": aiohttp.ClientError(f"offline {BASE_URL}")}},
    )

    with pytest.raises(HomeAssistantError, match="^Could not ") as caught:
        await _call(hass, service, entity_id, **payload)

    assert BASE_URL not in str(caught.value)


async def test_volume_is_never_written_from_a_useless_range(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A device reporting maximum below minimum is 'unknown range' on writes too.

    The read side already reports no level for a non-positive span; the write
    path used to compute one anyway — a slider drag would land somewhere in
    the inverted range instead of nowhere (roadmap).
    """
    state = fixture_json("getstate_streaming.json")
    state["volumeData"]["minVolume"] = 60
    state["volumeData"]["maxVolume"] = 50
    entity_id = await _player(hass, aioclient_mock, {GET_STATE: {"json": state}})

    await _call(hass, SERVICE_VOLUME_SET, entity_id, **{ATTR_MEDIA_VOLUME_LEVEL: 0.5})

    assert calls_to(aioclient_mock, SET_VOLUME) == 0
