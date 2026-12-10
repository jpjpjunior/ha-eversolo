# Eversolo (DMP-A10 & A-Series Enhanced)

[![License][license-shield]](LICENSE)
[![hacs][hacsbadge]][hacs]

_Enhanced Home Assistant integration for [Eversolo](https://www.eversolo.com/) streamers, optimized for performance, interactive panel control, and **DMP-A10** readiness._

Built on top of [tmeynell/ha-eversolo](https://github.com/tmeynell/ha-eversolo).

## Description

This custom component integrates Eversolo streamers into
[Home Assistant](https://www.home-assistant.io/) completely locally over your
LAN — no cloud account, no vendor app, and nothing to log into.

It targets Eversolo's **DMP-A** lineup, with active focus on the flagship
**DMP-A10** alongside the **DMP-A8** (Gen 1/2) and **DMP-A6**. **Verified on
DMP-A8 Gen 2 (firmware v1.1.50–v1.1.80); DMP-A10 admission is supported and
A10-ready paths are implemented from A-series API behavior, with live DMP-A10
hardware verification pending.** Entities are created dynamically from what
your specific unit reports over its local port-9529 API, so features like the
volume knob, master clock, subwoofer output, CD drive, analog DAC panel, and
DSP/EQ diagnostics appear automatically when supported by your hardware.

Setup currently admits any device whose model starts with `DMP-A`. For
unofficial testing on PLAY or T-series (T8/T10) units, see
[Trying this on a PLAY, T8 or T10](docs/trying-unsupported-models.md).

## What's New in This Branch

- **DMP-A10 Hardware Readiness & 1-Click Diagnostics:**
  - Added Home Assistant **Diagnostics** (`Download diagnostics` on the device page) with automatic host/MAC/credential redaction so DMP-A10 hardware capabilities (`getModel`, `getSystemSettings`, knob, subwoofer, and I/O payloads) can be inspected and expanded quickly.
  - Updated **Knob brightness** and **Knob color** writes to automatically prefer the device's own advertised setter URL before falling back to legacy A6 endpoints, ensuring compatibility with newer A-series knob displays.
  - Validated front-panel touch coordinates dynamically against each unit's live cast handshake resolution rather than assuming fixed DMP-A8 dimensions.
- **Off-Event-Loop Panel Streaming & CPU Optimization:**
  - Moved PyAV H.264 decoding and MJPEG re-encoding off Home Assistant's main asyncio event loop (`asyncio.to_thread`) so live dashboard viewing never causes UI lag or automation jitter.
  - Added P-frame-safe live MJPEG throttling (capped at 15 fps while still decoding every H.264 packet) to cut CPU and network bandwidth by over 60%.
  - Added fast 5-second TCP connect and drain timeouts to the cast socket so a sleeping or unreachable unit never stalls reconnect loops.
- **Interactive Panel Touch Control (`eversolo.tap_panel`):**
  - Added the `eversolo.tap_panel` entity action on the **Panel view** camera to inject real finger taps (`DOWN`/`UP`) directly onto the streamer's front panel over the cast socket.
  - Preserves the strict safety invariant that passive snapshots and live streams never emit touch input — taps are only ever sent in response to an explicit user action.
- **Remote-Control Keys & Panel Macros (`eversolo.send_key` / `eversolo.panel_macro`):**
  - Added the `eversolo.send_key` entity action on the media player to send one remote-control key (navigation, mute, volume) through the device's own `sendkey` endpoint — the same endpoint the volume step commands use, live-verified there; the wider `Key.*` set ships as candidates to confirm with `scripts/probe_sendkey.py`, and `Key.Power` is deliberately absent.
  - Added the `eversolo.panel_macro` entity action on the **Panel view** camera: an ordered tap sequence with per-tap waits, run through one cast session, every coordinate validated before anything is sent so a wrong one aborts the whole sequence.
  - Documented coordinates, recipes and a dashboard tap card in `docs/panel-macros.md`.
- **Targeted Settings Refreshes:**
  - Changed post-write confirmation refreshes (`switch`, `select`, `number`, and `media_player` source selection) to re-read **only the affected endpoint** instead of sequentially polling up to 12 settings endpoints on every click, making controls noticeably snappier and reducing HTTP load on the streamer.
- **Refined Screensaver & Visualization Behavior:**
  - Scoped the immediate volume-triggered screensaver keep-alive strictly to playback-blind passthrough inputs (TV/eARC and analog RCA), eliminating unnecessary writes during normal streaming or local playback.
  - Distinguished the streamer's Home/Apps menu (`-1/-1`) from the now-playing screen (`0/0`) so the **Visualization** select reports `unknown` on Home instead of falsely showing `off`, and requesting `off` from Home safely no-ops instead of toggling VU meters on.

### DMP-A10 Hardware Verification Roadmap

Once live diagnostics are captured from a DMP-A10, this branch is structured to cleanly add verified A10-specific capabilities:

- OLED volume knob brightness/theme verification and any additional display options exposed in `getKnobSettingOption`
- Dual subwoofer management (independent channel settings, Stereo/Mixer mode, crossover, gain, and delay where exposed)
- R-2R relay volume scaling and analog preamp / 12V trigger / OCXO master clock controls
- DSP and Eversolo Room Correction (ERC) profile selection and EQ controls

### Entities

| Platform | Name | Description |
| --- | --- | --- |
| Media Player | (the device itself) | Now playing, transport, volume/mute, source, and browsing/playing/searching the device's local music library |
| Binary Sensor | DSP active | Diagnostic: whether DSP is engaged for the currently selected input |
| Binary Sensor | EQ active | Diagnostic: whether output EQ is engaged (only on units that have an EQ side) |
| Button | Power off | Turns off device (only on units that report they accept it) |
| Button | Power on | Wakes the device over Wake-on-LAN (only on units that report they accept it) |
| Button | Reboot | Reboots device (only on units that report they accept it) |
| Camera | Panel view | The front panel's screen, mirrored passively without waking the display — off-event-loop snapshots on request, smooth 15 fps live streaming while a dashboard card is watching, and interactive touch via eversolo.tap_panel |
| Image | {option} preview | One per VU/spectrum style option, e.g. "VU meter 3 preview" (only on units with that style list) |
| Image | Selected spectrum preview | The currently selected spectrum style's picture, updating as the selection changes (only on units with that style list) |
| Image | Selected VU preview | The currently selected VU style's picture, updating as the selection changes (only on units with that style list) |
| Number | Knob brightness | Knob brightness, 0–100% (only on units with a knob) |
| Number | Screen brightness | Front display brightness, 0–100% |
| Select | DAC filter | Reconstruction filter for the analog outputs (only on units with that panel) |
| Select | Knob color | Selects knob light color or style (only on supported devices) |
| Select | Master clock | Internal or external clock (only on units with a clock input) |
| Select | Output routing | Routes audio to a socket the unit reports as connected |
| Select | Spectrum style | Selects between the spectrum styles the device lists |
| Select | Upsampling | Upsampling rate for the analog outputs (only on units with that panel) |
| Select | Visualization | What the front display shows (see the note below on its values) |
| Select | VU style | Selects between the VU meter styles the device lists |
| Sensor | Audio format | Diagnostic: current stream quality, e.g. PCM 44.1kHz/16bit |
| Sensor | Input | The live input's name, with the device's own icon as its picture |
| Switch | Auto-switch source (Internal Player) | Auto-switches to the Internal Player on built-in playback/Connect, instead of leaving you to select it by hand (see note below) |
| Switch | CD auto play | Starts a disc as soon as it is inserted (only on units with a CD drive) |
| Switch | EOS engine | Eversolo's original sampling-rate audio engine |
| Switch | Gapless playback | Plays consecutive tracks without a gap |
| Switch | Screen | Blanks or wakes the front display (see below) |
| Switch | Subwoofer output | Enables the subwoofer channel (only on units with a subwoofer output) |
| Switch | Suppress screensaver during playback | Keeps the device's screensaver from firing while something plays (see below) |

The media player takes the device's own name and carries no entity name of its
own, which is how Home Assistant names the one entity that _is_ the device.

### Actions (Services)

#### `eversolo.tap_panel`

Injects an explicit finger tap on the streamer's front panel using the live cast video stream's coordinate space (for example, `0..959` × `0..359` on a `960×360` stream). Coordinates are validated dynamically against the resolution reported by the streamer's handshake.

```yaml
action: eversolo.tap_panel
target:
  entity_id: camera.eversolo_dmp_a10_panel_view
data:
  x: 480
  y: 180
```

#### `eversolo.panel_macro`

Runs an ordered sequence of panel taps — wait, tap, wait, tap — through one panel-stream session. Each entry is `{x, y, delay_ms}` where `delay_ms` is the wait before that tap (0 to tap immediately), so a recipe can absorb the page transition its later taps assume. Every coordinate is checked before anything is sent: a wrong one aborts the whole sequence with the panel untouched. Coordinates live in the same space as `eversolo.tap_panel`; recipes, coordinate-finding and a dashboard tap card are in `docs/panel-macros.md`.

```yaml
action: eversolo.panel_macro
target:
  entity_id: camera.eversolo_dmp_a10_panel_view
data:
  taps:
    - {x: 480, y: 180, delay_ms: 1000}
    - {x: 480, y: 240}
```

#### `eversolo.send_key`

Sends one remote-control key to the streamer, the way the vendor's own on-screen remote does — navigation and panel keys work whatever input is active. `Key.VolumeUp`/`Key.VolumeDown` are verified against a real unit; the rest follow the vendor remote's key namespace — confirm them on your unit with `scripts/probe_sendkey.py` (see `docs/panel-macros.md`) before relying on one. There is deliberately no `Key.Power`: the power actions have their own confirmed endpoints. An unknown key is a silent no-op on the device, never an error.

```yaml
action: eversolo.send_key
target:
  entity_id: media_player.eversolo_dmp_a10
data:
  key: Key.Home
```

### Things worth knowing before you wire it into an automation

**Not every input supports every control.** On the TV/eARC input, for
example, the device doesn't respond to play/pause/skip, so those buttons show
as greyed out rather than doing nothing when pressed.

**CD is a source, not just a switch.** On units with a disc drive, selecting
`CD` as the source switches the device to its internal player and starts the
loaded disc playing — if the tray is empty, this fails with an error instead
of doing nothing. If you'd rather a disc start playing the moment you insert
it, use the separate CD auto play switch instead. The source reads back as
`CD` whenever a disc is loaded and playing.

**Auto-switch source fixes a real annoyance.** If you start playback from the
Eversolo app, Spotify Connect, or another built-in source, the device doesn't
always switch to show/use that input. Turn this switch on and the device will
automatically switch to the Internal Player whenever built-in playback or
Spotify Connect starts (this doesn't apply to Bluetooth).

**The Visualization dropdown and its automation value aren't the same text.**
The dropdown shows Off, VU meter and Spectrum, but automations must use
`off`, `vu_meter` or `spectrum`. When the streamer is sitting on its
Home/Apps menu rather than the now-playing view, the select reports `unknown`.

**The Screen switch reads the device's real state**, not just the last
command Home Assistant sent — so turning the screen on or off at the unit
itself shows up here within one poll. On an unrecognized UI locale, it falls
back to remembering the last command as an assumed-state toggle.

**Suppress screensaver during playback re-touches the device's own timeout.**
While this switch is on, the integration periodically re-writes the device's
own current screensaver timeout while playback is active, resetting the idle
clock without altering your configured timeout. On playback-blind passthrough
inputs (TV/eARC and analog RCA), any detected volume change also resets the
screensaver clock immediately. Off by default.

That re-write is also, incidentally, the only way this integration ever
touches the screen itself: if the device is already sitting on its
screensaver (or the screen is off) when a keep-alive cycle fires, the write
dismisses it back to the now-playing screen — confirmed live against a real
unit.

**A couple of images are loaded straight from the device, unencrypted.** The
Input sensor's icon, and occasionally the media player's now-playing picture
(a small source badge, not real album art — never shown for Bluetooth), come
directly from the device over plain `http://` rather than through Home
Assistant. If you access your Home Assistant over `https://`, your browser
may block these as insecure ("mixed content").

**Power buttons and the media player's power controls do the same thing.**
On models that support remote power-on, turning the media player on sends a
Wake-on-LAN magic packet, and turning it off sends the same command as the
Power Off button. Because an unreachable device and a powered-down unit look
identical on the network, boot-capable models show as `off` rather than
`unavailable` so `turn_on` stays callable.

**Local music library browsing and search** (units with a play queue only)
exposes Albums, Artists, and Recently Played via `browse_media` and track
search via `search_media`, with full `enqueue` (`play`/`replace`, `next`,
`add`) support. Folder browsing is intentionally excluded because the device's
folder endpoint returns SMB credentials in plain text.

## Requirements

- **Home Assistant 2026.4.0 or newer.** (Needed for the front-panel camera image.)
- The streamer reachable on your LAN at a stable address. Give it a DHCP
  reservation or a static IP; if it does move, `Reconfigure` follows it without
  losing your entities.

## Installation

### Install with HACS

Add your fork of this repository to [HACS](https://hacs.xyz/) as a custom
repository (category: **Integration**), install it, and restart Home
Assistant.

### Install manually

Copy the `eversolo` folder from `custom_components/` in this repository into
your Home Assistant `custom_components/` folder, then restart Home Assistant.

## Configuration

Home Assistant will usually find your streamer automatically under
`Settings → Devices & services → Discovered` — confirm it to finish setup.
Otherwise, click `Add integration`, search for `Eversolo`, and enter your
streamer's IP address or hostname (port `9529`, no credentials required).

Playback state (now playing, volume, input, visualization) is polled every
5 seconds. Slower settings (brightness, styles, routing, toggles) are polled
every 30 seconds, plus immediately for the affected setting after any write.

The optional **MusicBrainz / Cover Art Archive** lookup for Bluetooth tracks
is off by default and is the only traffic this integration ever sends outside
your local network.

## Diagnostics

To inspect your streamer's live capabilities (especially helpful for verifying
DMP-A10 firmware payloads), open the Eversolo device page in Home Assistant
and click **Download diagnostics**. Hostnames, IP addresses, MAC addresses,
and credentials are redacted automatically.

## Known limitations

- **DSP, EQ and room correction:** Currently read-only (`DSP active` / `EQ active`). Profile selection, 20-band PEQ editing, and room correction controls are planned once verified against live DMP-A10/A8 captures.
- **CD tray/ripping:** Playback, metadata, `CD` source selection, and CD auto play are supported; tray eject and ripping are not directly exposed as dedicated entities.
- **File manager and APK installer:** Out of scope.

## Licence

MIT — see [LICENSE](LICENSE).

[hacs]: https://hacs.xyz/
[hacsbadge]: https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge
[license-shield]: https://img.shields.io/github/license/tmeynell/ha-eversolo.svg?style=for-the-badge
