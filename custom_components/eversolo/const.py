"""Constants for eversolo."""

from logging import Logger, getLogger

LOGGER: Logger = getLogger(__package__)

NAME = "Eversolo"
DOMAIN = "eversolo"
ATTRIBUTION = ""

DEFAULT_PORT = 9529

# The coordinator polls at two speeds. The live tier (``getState``) runs every
# cycle; the settings tier runs every sixth cycle (~30 s) and after any write.
# Five seconds is fine for the seek bar because the frontend extrapolates from
# ``media_position_updated_at``.
LIVE_UPDATE_INTERVAL = 5
SETTINGS_REFRESH_CYCLES = 6

# The settings tier's endpoints are split across this many shards, one shard
# read per due cycle: a cycle then waits on a third of the tier instead of all
# of it — the device times out under parallel load, and twelve sequential
# reads stretch the whole cycle's tail. One shard every
# ``SETTINGS_REFRESH_CYCLES // SETTINGS_SHARD_COUNT`` cycles still lands each
# key on the same six-cycle sweep as before. Must divide
# SETTINGS_REFRESH_CYCLES; anything else falls back to one shard (the old
# whole-tier burst) in the coordinator.
SETTINGS_SHARD_COUNT = 3

# How many live cycles the DSP and EQ gates are waited for before their absence
# is read as "this unit has neither". Those two alone are carried by
# ``getState``, so unlike every other capability they can be *omitted* rather
# than answered, and the coordinator cannot tell that apart from a no.
#
# Bounded on purpose. The gates are latched once, so entities do not appear and
# vanish under a running Home Assistant; waiting indefinitely would therefore
# leave a unit that never reports them permanently undecided, which is a worse
# failure than the one being fixed.
#
# Counted in cycles *including* the one the profile landed on, so six is the
# profile's own cycle plus five more polls — 25 s at a 5 s interval, not 30.
# Worth knowing before anyone retunes this against a wall-clock target.
PROCESSING_GATE_CYCLES = 6

# How often the screensaver-suppression switch re-touches the device's idle
# clock while something plays. A same-value ``setScreensaverTime`` write resets
# that clock without changing the configured timeout (RESEARCH.md, "Ticket
# 09"), so this only has to land comfortably inside the shortest selectable
# timeout (5 minutes) — 18 live cycles at 5 s apiece is 90 s.
SCREENSAVER_KEEPALIVE_CYCLES = 18

# The CD is not a hardware input: a disc plays through the internal player, so
# the "CD" source is synthetic and selecting it just switches the input there.
CD_SOURCE = "CD"
INPUT_INTERNAL_PLAYER = "XMOS"

# ``addLocalSongsToPlayQueue``'s ``type`` param — what ``id`` names (#48).
# Recovered from the mined ``MusicServer.addLocalSongsToPlayQueue`` handler
# (docs/api-endpoints.md) and confirmed live 2026-08-31: the endpoint also
# accepts playlist (3) and composer (4), out of scope here — the browse tree
# (#47) only ever produces track/album/artist ids.
QUEUE_CONTENT_TRACK = 0
QUEUE_CONTENT_ALBUM = 1
QUEUE_CONTENT_ARTIST = 2

# The same endpoint's ``playType`` param — where the content lands relative to
# what's already queued. Live-verified 2026-08-31 against a real device: 1
# inserts right after the current track (HA's ``enqueue: next``), 2 appends to
# the end without touching what's playing (``enqueue: add``), 3 adds the
# content and starts it playing immediately (``enqueue: play``/``replace``,
# paired with clearing the queue first — see ``async_play_media``).
QUEUE_ACTION_NEXT = 1
QUEUE_ACTION_ADD = 2
QUEUE_ACTION_PLAY = 3

# Top-level ``playType`` for Bluetooth — see ``EversoloPlayback.from_state``.
# The only source ``from_state`` never gives a cover for, hence the one the
# optional MusicBrainz lookup (#18) targets.
PLAY_TYPE_BLUETOOTH = 4

# Top-level ``playType`` values for inert passthrough inputs (11 = TV/eARC,
# 12 = analog RCA) where the device leaves ``playStatus`` stuck at 1 with
# ``isCanChangePlayStatus`` false — see ``EversoloPlayback.is_playing`` (#98).
PLAY_TYPES_PLAYBACK_BLIND = frozenset({11, 12})

# Top-level ``loopModel`` values, live-verified (ticket 14, 2026-08-22) against
# observed skip order and end-of-track/end-of-queue behaviour — deliberately
# not the usual "0 = off" convention. See ``EversoloPlayback.loop_model``.
LOOP_MODEL_REPEAT_ALL = 0
LOOP_MODEL_REPEAT_ONE = 1
LOOP_MODEL_SHUFFLE = 2
LOOP_MODEL_OFF = 3

# Bundled fallback art for a disc the device has found no metadata for (#65) —
# the song-id cover lookup has nothing to return in that case. Served by HA
# itself, not the device, so this is a path rather than a device-relative one;
# ``media_player``'s own image-fetch machinery already resolves a hostname-less
# URL against HA's own base URL (see ``_async_fetch_image_from_cache``).
DEFAULT_CD_IMAGE_URL_PATH = f"/api/{DOMAIN}/default_cd.svg"

# The power menu's tag for the screen. ``setPowerOption?tag=screen`` toggles the
# front display, and the tag appearing in ``getPowerOption`` is the only thing
# that says the unit has a screen to switch — nothing anywhere reports whether
# it is currently on.
POWER_TAG_SCREEN = "screen"

# The power menu's ``screen`` entry carries no state field, only a label the
# firmware recomputes per request from ``zidoo.close.screen.mode`` — resolved
# in the *device's* own UI locale, which the integration cannot ask for
# (RESEARCH.md, "Screen power state is reported"). Ticket 18
# (docs/screen-power-label-locales.md) recovered every translation the app
# ships of the two resource strings behind it and confirmed the "off" set and
# "on" set share no members across all 13 locales or with any other UI text,
# so a locale-blind membership test is safe: no need to know which language
# the unit is set to.
#
# ``auto_radio_open`` is the label shown while the screen is physically off,
# ``auto_radio_sleep`` while it is on — backwards from what the resource names
# suggest; the names are an internal vendor label, only the resolved text
# matters here.
SCREEN_LABELS_WHEN_OFF = frozenset(
    {
        "Screen on",  # default (English)
        "画面オン",  # ja
        "Bildschirm ein",  # de
        "打开屏幕",  # zh
        "Ekran włączony",  # pl
        "Ecran allumé",  # fr
        "Ekranı aç",  # tr
        "Obrazovka zapnutá",  # cs
        "Pantalla encendida",  # es
        "Schermo acceso",  # it
        "Tela ligada",  # pt
        "Экран включен",  # ru
        "打開屏幕",  # zh-rHK / zh-rTW
    }
)
SCREEN_LABELS_WHEN_ON = frozenset(
    {
        "Screen off",  # default (English)
        "画面オフ",  # ja
        "Bildschirm aus",  # de
        "关闭屏幕",  # zh
        "Zastawiać parawanem",  # pl
        "Ecran éteint",  # fr
        "Ekranı kapat",  # tr
        "Obrazovka vypnutá",  # cs
        "Pantalla apagada",  # es
        "Schermo spento",  # it
        "Tela desligada",  # pt
        "Экран выключен",  # ru
        "關閉屏幕",  # zh-rHK / zh-rTW
    }
)

# Wake-on-LAN ports the unit answers a magic packet on. Port 9 is what #10's
# F5 proved wakes this firmware in ~15 s; 9517 is what the vendor's own app
# broadcasts to (``WakeThread.wakeOnLan``, the app's only wake mechanism —
# there is no HTTP boot endpoint anywhere in it). Both cost one extra
# datagram, so both are sent; see RESEARCH.md "Power-on is Wake-on-LAN, and
# nothing else".
WAKE_ON_LAN_PORTS = (9, 9517)

# Gap before the retry send. Live-tested 2026-08-18 (RESEARCH.md, "A single WoL
# magic packet can silently fail; the integration doesn't retry"): sends timed
# at a ~15-16 s gap since power-off went unanswered every time, sends at 30 s+
# woke the unit every time — the unit's NIC isn't listening for a magic packet
# immediately after the soft-off command, not random packet loss. 20 s clears
# every observed failure with margin.
WAKE_ON_LAN_RETRY_DELAY = 20

# Remote-control keys the ``send_key`` entity service accepts (#41), through the
# Zidoo-lineage ``/ZidooControlCenter/RemoteControl/sendkey`` endpoint. Only
# ``Key.VolumeUp``/``Key.VolumeDown`` are live-verified on the reference unit —
# they are the volume step methods' own spellings (api.py); the rest follow the
# same ``Key.*`` namespace the vendor's on-screen remote sends and are accepted
# here on that basis, for the probe script to confirm live and trim. The device
# answers HTTP 200 whether or not it knows a key, so an unknown one is a no-op
# on the unit, not an error — a wrong entry can never do damage this way, which
# is also why ``Key.Power`` is deliberately absent: the power actions already
# have their own confirmed endpoints and nothing needs a second path there.
REMOTE_KEYS = frozenset(
    {
        "Key.VolumeUp",  # live-verified: async_volume_up's own endpoint
        "Key.VolumeDown",  # live-verified: async_volume_down's own endpoint
        "Key.Mute",
        "Key.Home",
        "Key.Back",
        "Key.OK",
        "Key.Menu",
        "Key.Up",
        "Key.Down",
        "Key.Left",
        "Key.Right",
    }
)

# Tags in the getSystemSettings tree, which is where the device reports both
# that a feature exists — its tag is absent on units without the hardware — and,
# for a ``?switch=`` toggle, whether it is currently on.
SETTING_TAG_CD_AUTO_PLAY = "SettingsItemTagCDAutoPlay"
SETTING_TAG_SUBWOOFER = "SettingsItemTagSubOutput"
SETTING_TAG_MASTER_CLOCK = "SettingsItemTagMasterClock"
SETTING_TAG_ANALOG_PANEL = "SettingsItemTagXLROutput"
SETTING_TAG_KNOB_COLOR = "SettingsItemTagKnobLightColorList"
SETTING_TAG_GAPLESS = "SettingsItemTagGallessnewPlay"
SETTING_TAG_EOS_ENGINE = "SettingsItemTagEOSEngine"
SETTING_TAG_AUTO_CHANGE_SOURCE = "SettingsItemTagAutoChangeSource"
SETTING_TAG_SCREEN_BRIGHTNESS = "SettingsItemTagScreenBrightness"
SETTING_TAG_VU_MODE = "SettingsItemTagVUMode"
SETTING_TAG_SPECTRUM_MODE = "SettingsItemTagSpPlayMode"
SETTING_TAG_SCREENSAVER = "SettingsItemTagScreensaver"
# The subwoofer's own on/off lives one level down, inside the sub-page
# ``SETTING_TAG_SUBWOOFER`` points at, not in the main tree.
SETTING_TAG_SUBWOOFER_SWITCH = "SettingsItemTagSubSwitchEnable"

# Options-flow key for the MusicBrainz/Cover Art Archive Bluetooth cover-art
# lookup (#18). Off by default: unlike every other read in this integration,
# enabling it sends the current track's artist/title/album off-LAN.
CONF_ENABLE_MUSICBRAINZ_LOOKUP = "enable_musicbrainz_lookup"

# MusicBrainz's own search API and Cover Art Archive's per-release front-cover
# redirect, per https://musicbrainz.org/doc/MusicBrainz_API and
# https://musicbrainz.org/doc/Cover_Art_Archive/API. Only the search step is
# rate-limited by MusicBrainz's policy; Cover Art Archive has none of its own.
MUSICBRAINZ_SEARCH_URL = "https://musicbrainz.org/ws/2/release"
COVER_ART_ARCHIVE_URL = "https://coverartarchive.org/release"
MUSICBRAINZ_CONTACT_URL = "https://github.com/tmeynell/ha-eversolo"
# MusicBrainz declines outright above ~1 request/second average per IP.
MUSICBRAINZ_MIN_REQUEST_INTERVAL = 1.0
