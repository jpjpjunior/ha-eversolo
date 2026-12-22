#!/usr/bin/env python3
# ruff: noqa: T201 — a CLI probe prints; the T201 ban targets the integration, not its tools.
"""Probe which remote-control keys a streamer's sendkey endpoint really acts on (#41).

The integration's ``eversolo.send_key`` offers exactly the keys in
``custom_components/eversolo/const.py``'s ``REMOTE_KEYS``. Only
``Key.VolumeUp``/``Key.VolumeDown`` are live-verified; the endpoint answers
HTTP 200 with a status body whether or not it knows a key, so *no response
proves anything* — the only witness is the front panel itself. This script
sends the candidate keys one at a time, pausing after each so you can watch
the panel and record what it visibly did, then prints a summary you can turn
straight into an edit of ``REMOTE_KEYS``.

Requires nothing but Python 3's standard library, and talks only to the host
you point it at, on the same port the integration uses.

Usage:

    python3 scripts/probe_sendkey.py --host 192.168.0.60
    python3 scripts/probe_sendkey.py --host 192.168.0.60 --keys Key.Home,Key.Back
    python3 scripts/probe_sendkey.py --host 192.168.0.60 --fast   # no pausing

Safety: the candidate list deliberately contains no ``Key.Power`` — a probe
must never be able to power the unit down — and every key it sends is one the
integration itself offers.
"""

from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request

# The same keys REMOTE_KEYS offers, minus the two that are already
# live-verified (they are the volume step methods' own spellings). Keep this
# list in step with const.py so probe results map 1:1 onto an edit there.
CANDIDATE_KEYS = (
    "Key.Mute",
    "Key.Home",
    "Key.Back",
    "Key.OK",
    "Key.Menu",
    "Key.Up",
    "Key.Down",
    "Key.Left",
    "Key.Right",
)

PATH = "/ZidooControlCenter/RemoteControl/sendkey"


def send_key(host: str, port: int, key: str) -> tuple[int, str]:
    """GET the sendkey endpoint for one key; return (http status, body text)."""
    url = f"http://{host}:{port}{PATH}?key={urllib.parse.quote(key, safe='')}"
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode(errors="replace").strip()
    except urllib.error.HTTPError as exception:
        return exception.code, exception.read().decode(errors="replace").strip()
    except (urllib.error.URLError, TimeoutError, OSError) as exception:
        return 0, f"connection error: {exception}"


def main() -> None:
    """Send each candidate key, pausing for a human witness between sends."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", required=True, help="the streamer's IP or hostname")
    parser.add_argument(
        "--port", type=int, default=9529, help="API port (default 9529)"
    )
    parser.add_argument(
        "--keys",
        default=",".join(CANDIDATE_KEYS),
        help="comma-separated keys to send (default: the integration's unverified set)",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="send without pausing — only useful when you know the vocabulary",
    )
    arguments = parser.parse_args()

    keys = [key.strip() for key in arguments.keys.split(",") if key.strip()]
    if any(key.lower() == "key.power" for key in keys):
        parser.error("Key.Power is forbidden in probe_sendkey.py")
    print(
        f"Probing {len(keys)} keys on {arguments.host}:{arguments.port} — "
        "watch the front panel after each send.\n"
    )

    results: list[tuple[str, str]] = []
    for index, key in enumerate(keys):
        status, body = send_key(arguments.host, arguments.port, key)
        try:
            pretty = json.dumps(json.loads(body))
        except json.JSONDecodeError:
            pretty = body or "(empty body)"
        print(f"[{index + 1}/{len(keys)}] {key}  ->  HTTP {status}  {pretty}")
        if arguments.fast:
            verdict = "unwatched"
        else:
            answer = input(
                "    What did the panel do? [ok / nothing / <note>, Enter=ok]: "
            ).strip()
            verdict = answer or "ok"
        results.append((key, verdict))
        print()

    print("Summary — turn this straight into an edit of REMOTE_KEYS in const.py:")
    for key, verdict in results:
        marker = "KEEP  " if verdict not in ("nothing", "dud") else "DUD   "
        print(f"  {marker} {key:<16} {verdict}")


if __name__ == "__main__":
    main()
