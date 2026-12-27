# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and version numbers follow the
SemVer contract in `CONTRIBUTING.md`.

## [Unreleased]

## [1.4.0] - 2026-012-27

### Added

- The `eversolo.send_key` entity action on the media player: sends one remote-control key (navigation, mute, volume) through the device's own `sendkey` endpoint — the endpoint the volume step commands already use, live-verified for `Key.VolumeUp`/`Key.VolumeDown`. The rest of the offered set follows the vendor remote's `Key.*` namespace and is meant to be confirmed live with `scripts/probe_sendkey.py` before it is relied on; `Key.Power` is deliberately not offered (#41).
- The `eversolo.panel_macro` entity action on the "Panel view" camera: an ordered sequence of taps, each optionally preceded by a wait, run through one cast session. Every coordinate is validated against the stream's live bounds before anything is sent, so a wrong one aborts the whole sequence with the panel untouched (#41).
- `docs/panel-macros.md`: how to find panel coordinates, the key table with its verification status, macro recipes, and a dashboard tap-card example (#41).
- The "Panel view" camera's state attributes now report the cast stream's live dimensions (`stream_width`, `stream_height`) once a handshake has landed — the numbers panel-macro and tap coordinates are found against.

### Changed

- The settings tier's twelve endpoints are read one shard (four endpoints) per due polling cycle instead of all twelve in a single burst: the device times out under parallel load and every read runs in sequence, so a whole-tier cycle stretched its tail for every entity on the device. Each key still lands on the same six-cycle sweep as before — the burst per cycle shrinks, the staleness does not (roadmap).
- The media library trims each branch answer to the 5,000-entry cap it actually asked for, so a device (or anything interposed on the network) that ignores the `count` parameter cannot flood the media browser with an unbounded tree (roadmap).

### Fixed

- A unit that was already off when Home Assistant started showed its media player as unavailable for as long as it stayed off, instead of off: the first profile read fails while the unit is silent, nothing has latched yet, and no carve-out could vouch for it. A unit the config flow proved lives at this host now reads as off through that silence (wake controls stay gated on the profile read, so nothing is offered to a unit that has never said it accepts them). In the same state the Power On button went unavailable with the device — unpressable at exactly the moment it exists for — so it now stays available while the unit is silent; reboot and power off keep the plain rule and go unavailable with it.
- Running a `eversolo.panel_macro` could stall or drop the streamer's cast server mid-macro: `setcastmode` streams ~40 fps for as long as the macro holds its session open, and with nothing draining the TCP receive buffer across a multi-second sequence it fills and stalls. The macro's session now discards incoming stream packets while it runs, logging at DEBUG if the stream ends or dies before the macro finishes.
- Comms faults during volume, seek, mute, transport and power-off commands surfaced as raw integration errors that could carry the device's address into every surface rendering the error. Every media-player action now wraps comms faults the way `send_key` already did — a clean "Could not …" naming the action, with the URL kept to the debug log (roadmap).
- Volume is never written from an unusable device range: a unit reporting `maxVolume` below `minVolume` already showed an unknown slider level, but a volume-set computed and sent a value from the inverted range anyway. The write is now ignored, matching the read side (roadmap).

### Security

- A dedicated security-review round (#43) hardened every surface the device's own answers flow through. Malformed device-controlled values can no longer inject query parameters into the thumbnail and screensaver-write URLs (ids are coerced before use, unusable ones drop the thumbnail or refuse the write); HTTP redirects are refused outright on the device API rather than followed; cover-art redirect targets from the Cover Art Archive are accepted only over HTTPS; a hostile cast handshake can no longer widen the stream dimensions tap coordinates are validated against; an unknown cast packet type ends the session as a handled error instead of crashing the entity; and malformed library entries are skipped by the media browser instead of raising. Comms-fault logs no longer carry the configured host at WARNING level, and migration logs no longer write the device's MAC at INFO — both stay in DEBUG.

## [1.3.1] - 2026-09-01

### Fixed

- "Suppress screensaver during playback" did nothing on the TV (eARC) input: the device has no
  way to report whether audio is actually flowing over eARC, so playback alone could never keep
  the screensaver at bay there. The keep-alive now also re-touches the device's screensaver
  timeout immediately on any detected volume change — from the device, its remote, or Home
  Assistant — which catches this case on every input, not just eARC.
- `media_player.eversolo` could read as playing forever on an inert passthrough input (TV/eARC,
  analog RCA): the device leaves `playStatus` stuck at `1` even with nothing playing. `is_playing`
  now also requires the device's own `can_change_play_status` flag.

## [1.3.0] - 2026-08-31

### Added

- The manual add form now checks for Eversolo devices already found on your network and offers
  any as a pick alongside the host field, so setting one up no longer requires knowing its IP
  address up front. A network with none found (or one not yet caught by Home Assistant's own
  discovery) falls back to today's bare host-entry form (#27).
- Camera platform: a "Panel view" snapshot entity, opening the device's screen-mirror socket for
  one frame per fetch instead of polling a still-image endpoint (#38).
- The "Panel view" camera now streams live at the device's own capture rate (~40 fps) while a
  dashboard card is actually viewing it, instead of only ever offering a single still snapshot.
  The screen-mirror session opens for the life of the viewing request and closes the moment it
  ends; a mid-stream drop (device asleep, socket reset) reconnects with backoff rather than
  leaving the entity stuck (#39).
- A "Suppress screensaver during playback" switch. The device's screensaver runs on a pure
  idle-since-last-write clock, blind to playback, with no app-level flag to turn it off during
  playback — so while the switch is on and something is playing, the integration periodically
  re-writes the device's own current screensaver timeout, which resets that clock without
  changing anything you configured. Off by default (#41).
- Shuffle and repeat, exposed via Home Assistant's native controls (only on units that report a
  play mode) (#46).
- The media player can browse the device's local music library — Albums, Artists and Recently
  Played — and play a track, album or artist from there or from HA's `search_media`, replacing
  the current queue by default or adding to it via the usual `enqueue` options. Folder browsing
  is deliberately left out: the device's own folder listing leaks your SMB share password in
  plain text (#47, #48, #49).

### Removed

- **Breaking:** the `panel_screenshot` image entity, replaced by the new Camera "Panel view"
  entity above. Its `getScreenShot` transport woke the physical unit's display and popped up an
  on-screen dialog on every poll; the screen-mirror socket the replacement uses is passive and
  never does either. Anyone with `image.<name>_panel_screenshot` on a dashboard or in an
  automation needs to switch to the new `camera.<name>_panel_view` entity — the old `unique_id` is
  gone from the entity registry, not just renamed (#38).

### Changed

- SSDP discovery of a new device now shows a confirmation form instead of auto-creating the
  entry, with the same MusicBrainz cover-art toggle the manual add flow offers; rediscovery of an
  already-configured device still heals its host silently (#63).
- Both the discovery card and the entry title now use the device's own name (set in the Eversolo
  app), falling back to the model, instead of always showing the bare model name (#63, #73).
- Renaming the streamer in the Eversolo app now updates its HA device name on the next poll,
  instead of staying stuck on whatever name it had when the entry was added (#73).

### Fixed

- Selecting `CD` with a malformed (but non-empty) disc-list response now raises the same clean
  "No disc is loaded" error instead of an unhandled exception (#59).
- The current-selection VU/spectrum preview images now update their served picture when the
  selection changes, instead of staying stuck on whichever picture was fetched first (#58).
- The `av` dependency no longer hard-pins an exact version, which could conflict with the exact
  `av` pin Home Assistant Core bundles as one of its own base dependencies and leave the
  `eversolo` config entry stuck `not_loaded` (#80).
- The screen switch now reads the device's real screen state on every poll instead of only
  remembering its own last command, so turning the screen on or off at the unit itself shows up
  here within one poll (#42).
- Album covers in the local-library browser were blank — the shared `getImage` URL helper always
  sent the parameter that's correct for a currently-playing track or disc, which 806s for an
  album id; it now sends the right one for each.

## [1.2.0] - 2026-08-25

### Added

- SSDP auto-discovery — Home Assistant can find the streamer on its own (#19, #23).
- Auto-switch source entity that switches to the Internal Player when built-in playback or
  Connect starts (#34, #44).
- Image entities: a live panel screenshot (#37, #50), a preview per VU/spectrum style option
  (#17, #21), and current-selection previews that track the active VU/spectrum style (#32, #51).
- MusicBrainz cover-art toggle for Bluetooth playback, now offered during initial device setup
  as well as via `Configure` (#18, #22, #45).
- `docs/trying-unsupported-models.md`, an unofficial path for PLAY/T8/T10 owners to try the
  integration and report back (#33).

### Changed

- Selecting the `CD` source now plays the loaded disc directly instead of only switching input
  (#36, #57).

### Fixed

- Source no longer misreports `CD` for internal-player playback that isn't actually a disc
  (#35, #52).
- Cover Art Archive lookups now request the `-500` thumbnail instead of the bare front redirect
  (#30).
- Added the config-flow label the MusicBrainz toggle was missing on the add-device form (#62).

## [1.1.0] - 2026-08-18

First public release.

### Added

- Media player: now playing, transport, volume/mute and source.
- Diagnostic sensors: DSP active, EQ active, audio format.
- Controls: power off/on/reboot, knob and screen brightness, DAC filter, output routing,
  upsampling, visualization, VU/spectrum style, knob color.
- Switches: CD auto play, EOS engine, gapless playback, screen, subwoofer output.

[Unreleased]: https://github.com/tmeynell/ha-eversolo/compare/1.3.1...HEAD
[1.3.1]: https://github.com/tmeynell/ha-eversolo/compare/1.3.0...1.3.1
[1.3.0]: https://github.com/tmeynell/ha-eversolo/compare/1.2.0...1.3.0
[1.2.0]: https://github.com/tmeynell/ha-eversolo/compare/1.1.0...1.2.0
[1.1.0]: https://github.com/tmeynell/ha-eversolo/releases/tag/1.1.0
