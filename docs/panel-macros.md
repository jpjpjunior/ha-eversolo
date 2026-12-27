# Driving the front panel: keys, macros and the tap card (#41)

Three entity actions drive the front panel, and all three are read-only until
you deliberately call them — nothing here ever fires from polling:

| Action | Targets | What it does |
| --- | --- | --- |
| `eversolo.tap_panel` | Panel view camera | One finger tap at stream coordinates `(x, y)` |
| `eversolo.panel_macro` | Panel view camera | An ordered sequence of taps, each optionally preceded by a wait |
| `eversolo.send_key` | Media player | One remote-control key, as the vendor's on-screen remote sends |

## Coordinates: how to find them

Coordinates live in the **cast stream's own resolution**, not the physical
panel's — a DMP-A8 streams at 960×360 while its panel is 1600×600, and the
integration validates every coordinate against the resolution the unit's
handshake reports this session, so any model's stream shape is honoured
automatically. To find a coordinate:

1. Open the **Panel view** camera on a dashboard and take a snapshot, or watch
   the live stream.
2. Note the stream resolution (`stream_width` and `stream_height` in the
   **Panel view** entity's attributes once a snapshot, stream, or tap has run).
3. Scale: a button that sits at the middle of the screen on a 960×360 stream is
   roughly `x: 480, y: 180`.

Values marked `【…】` in the recipes below are placeholders — every unit's
panel layout differs, so measure them on your own hardware before relying on
them.

## `eversolo.send_key`: the key set

The service sends one key per call through the device's own
`/ZidooControlCenter/RemoteControl/sendkey` endpoint — the same endpoint the
volume step commands use, which is what makes it live-verified for:

| Key | Status |
| --- | --- |
| `Key.VolumeUp`, `Key.VolumeDown` | **Live-verified** — the volume step methods' own spellings |
| `Key.Mute`, `Key.Home`, `Key.Back`, `Key.OK`, `Key.Menu`, `Key.Up`, `Key.Down`, `Key.Left`, `Key.Right` | **Candidate** — follows the vendor remote's `Key.*` namespace; confirm on your unit before relying on one |

The device answers HTTP 200 whether or not it recognises a key, so an unknown
key is a silent no-op on the unit, never an error. That also means the
candidate rows above can only be settled by watching the panel — run the probe:

```console
$ python3 scripts/probe_sendkey.py --host 192.168.0.60
[1/9] Key.Mute  ->  HTTP 200  {"status": 200}
    What did the panel do? [ok / nothing / <note>, Enter=ok]: ok
...
Summary — turn this straight into an edit of REMOTE_KEYS in const.py:
  KEEP  Key.Mute          ok
  DUD   Key.Menu          nothing
```

and trim `REMOTE_KEYS` in `custom_components/eversolo/const.py` to the keys
your unit visibly honours. `Key.Power` is deliberately absent: the power
actions already have their own confirmed endpoints, and a remote-key service
must not grow a second path to them.

## `eversolo.panel_macro`: sequences that land or don't

Each entry is `{x, y, delay_ms}` where `delay_ms` is the wait **before** that
tap (`0` to tap immediately), so a recipe can absorb the page transition its
later taps assume. The whole sequence runs through one cast session, and every
coordinate is validated **before anything is sent** — a typo in the middle
aborts the sequence with the panel untouched. Caps: at most 25 taps, each wait
at most 5000 ms, enough headroom for any real navigation recipe.

A recipe that opens the DSP/EQ page, waits for the transition, and taps a
preset slot:

```yaml
action: eversolo.panel_macro
target:
  entity_id: camera.eversolo_dmp_a10_panel_view
data:
  taps:
    - {x: 【480】, y: 【180】, delay_ms: 800}   # DSP/EQ tab — measure on your unit
    - {x: 【240】, y: 【260】, delay_ms: 0}     # preset slot on the page it opens
```

## A tap card for the dashboard

`picture-elements` overlays buttons on the live stream; each overlay's tap
action calls the integration. This example puts two fixed buttons in the
panel's menu bar and lets you tap the lower half of the screen directly:

```yaml
type: picture-elements
entity: camera.eversolo_dmp_a10_panel_view
camera_view: live
elements:
  - type: icon
    icon: mdi:home
    style: {top: 4%, left: 8%, color: white}
    tap_action:
      action: perform-action
      perform_action: eversolo.send_key
      target:
        entity_id: media_player.eversolo_dmp_a10
      data: {key: Key.Home}
  - type: icon
    icon: mdi:arrow-left
    style: {top: 4%, left: 16%, color: white}
    tap_action:
      action: perform-action
      perform_action: eversolo.send_key
      target:
        entity_id: media_player.eversolo_dmp_a10
      data: {key: Key.Back}
  - type: state-label   # a whole-surface transparent tap layer
    entity: camera.eversolo_dmp_a10_panel_view
    title: ''
    style: {top: 55%, left: 50%, width: 100%, height: 90%, color: transparent}
    tap_action:
      action: perform-action
      perform_action: eversolo.tap_panel
      target:
        entity_id: camera.eversolo_dmp_a10_panel_view
      data:
        x: 【480】   # picture-elements does not report click coordinates;
        y: 【270】   # a fixed point is the honest approximation
```

The honest limitation: Lovelace does not hand an action the click position, so
the overlay layer taps one fixed point. For true position-accurate tapping the
recipe is the automation route — `eversolo.panel_macro` with coordinates you
measured — or a small custom card that reads the click event. The two icons
above need no coordinates at all, which is why `eversolo.send_key` is the
cheap default for panel navigation.

## Screensaver and dialogs

Navigation keys double as dismissal: a `Key.Home` or `Key.Back` on an
automation trigger (motion in the listening room, a media_player state change)
dismisses whatever dialog or screensaver the panel drifted into, without
touching any setting — the screensaver *timeout* still belongs to the
**Screen** switch and brightness controls; keys only dismiss, they do not
reconfigure.
