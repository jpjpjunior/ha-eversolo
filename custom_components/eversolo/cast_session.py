"""Cast-mode session client for the front-panel screen mirror (#38).

Wraps the port-9529 ``setcastmode`` handshake and the raw TCP socket it hands back — the same
passive, read-only mechanism the vendor's phone/web apps use for live screen mirroring. Opening a
session and reading frames off it never wakes the panel or shows anything on it, unlike the
``getScreenShot`` transport this replaces (RESEARCH.md's 2026-08-30 entry).

This module is the shared client #39 (full-rate live view), #40 (tap-to-control) and #41 (panel
macros) all build on. Passive reading (snapshots and live streams) never writes to the socket;
touch packets are only ever emitted via :meth:`CastSession.async_tap` from an explicit user action.

Wire protocol, recovered from ``VideoPacket.fromArray`` / ``VideoPacket$Flag`` /
``MediaPacket$Type`` (``classes3.dex``, scope: all 10 DEX complete) and verified live against
``192.168.0.63`` on firmware ``v1.1.80``:

    [4-byte BE length N][N bytes payload]
      payload[0]     type   VIDEO=1, AUDIO=0
      payload[1]     flag   FRAME=0, KEY_FRAME=1, CONFIG=2, END=4
      payload[2:10]  presentationTimeStamp, 8-byte BE
      payload[10:]   H.264, Annex-B on the wire
"""

from __future__ import annotations

import asyncio
import contextlib
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import Self

from .api import EversoloApiClient, EversoloApiClientError
from .const import LOGGER

# Length prefix (4 bytes) + the fixed type/flag/pts header (1+1+8) that precedes the H.264 payload.
_LENGTH_PREFIX_BYTES = 4
_PAYLOAD_HEADER_BYTES = 10
# Upper bound on one framed packet to guard against memory exhaustion on corrupt
# or hostile length prefixes (4 MiB comfortably clears any H.264 panel keyframe).
_MAX_PACKET_BYTES = 4 * 1024 * 1024
# Bound on TCP connect and touch-write drains so a sleeping or unreachable device
# fails fast instead of waiting out an OS TCP timeout.
_CONNECT_TIMEOUT_SECONDS = 5.0


class PacketType(IntEnum):
    """``MediaPacket$Type`` — which track a framed packet belongs to."""

    AUDIO = 0
    VIDEO = 1


class PacketFlag(IntEnum):
    """``VideoPacket$Flag`` — what kind of video packet this is.

    ``END`` is genuinely ``4``, not ``3`` — a gap in the numbering the device's own wire format
    carries, not a transcription slip here.
    """

    FRAME = 0
    KEY_FRAME = 1
    CONFIG = 2
    END = 4


class TouchAction(IntEnum):
    """Android ``MotionEvent`` action constants accepted on the cast socket (#40)."""

    DOWN = 0
    UP = 1
    MOVE = 2


class CastCoordinateError(ValueError):
    """A requested panel coordinate lies outside the stream's dimensions."""


def encode_touch_event(
    action: TouchAction, x: int, y: int, *, button_state: int = 0
) -> bytes:
    """Encode one 16-byte big-endian touch packet for the cast socket (#40).

    Wire format verified from ``Scrcpy.touchEvent`` (``classes3.dex``) and
    live-tested on ``v1.1.80``: four big-endian int32s
    ``[action, buttonState, x, y]``.
    """
    return struct.pack(">iiii", int(action), button_state, x, y)


@dataclass(frozen=True)
class CastPacket:
    """One framed packet read off an open cast session's socket."""

    type: PacketType
    flag: PacketFlag
    pts: int
    data: bytes


@dataclass(frozen=True)
class CastHandshake:
    """A cast session's own connection details, as the device just allocated them.

    ``video_width``/``video_height`` are the stream's real, downscaled resolution and are what
    decoding must use; ``device_width``/``device_height`` describe the physical panel (1600x600 on
    the DMP-A8) and are carried here only as metadata — never used to size a decode. ``is_rotated``
    is likewise unused by the decode path: every capture taken so far has reported ``False`` on the
    DMP-A8's fixed panel, so there is no real device state yet to justify rotating a frame — parsed
    and kept here so a caller (or a future capability check) can notice if that ever changes.
    """

    port: int
    ip: str
    video_width: int
    video_height: int
    device_width: int
    device_height: int
    is_rotated: bool
    is_show_menu: bool

    @classmethod
    def from_payload(cls, payload: dict, fallback_host: str) -> Self:
        """Parse a ``setcastmode?mode=1`` reply.

        ``ip`` falls back to the host the handshake itself was sent to — every capture so far has
        echoed the same host back, but nothing guarantees a firmware always will. Raises
        :class:`CastSessionError`, not ``KeyError``, if a required field is missing — firmware
        without this endpoint answers the same way the old ``getScreenShot`` transport did, HTTP
        200 with a JSON error body (``{"status":804,"msg":"Url error"}``) rather than a real
        handshake, and callers only catch the former.
        """
        try:
            port = payload["port"]
            video_width = payload["videoWidth"]
            video_height = payload["videoHeight"]
            handshake = cls(
                port=port,
                ip=payload.get("ip") or fallback_host,
                video_width=video_width,
                video_height=video_height,
                device_width=payload["deviceWidth"],
                device_height=payload["deviceHeight"],
                is_rotated=bool(payload.get("isRotated", False)),
                is_show_menu=bool(payload.get("isShowMenu", False)),
            )
        except KeyError as exception:
            raise CastSessionError(
                f"cast handshake reply is missing {exception}: {payload}"
            ) from exception
        if (
            isinstance(port, bool)
            or not isinstance(port, int)
            or not (1 <= port <= 65535)
        ):
            raise CastSessionError(
                f"cast handshake reply carried invalid port {port!r}"
            )
        for name, dimension in (
            ("videoWidth", video_width),
            ("videoHeight", video_height),
        ):
            # The dimensions gate tap validation (`validate_point`) and feed
            # the touch packets, so a hostile or corrupt handshake must not be
            # able to widen them past anything a panel stream can produce —
            # and past what a 4-byte big-endian int32 can carry.
            if (
                isinstance(dimension, bool)
                or not isinstance(dimension, int)
                or not (1 <= dimension <= 16384)
            ):
                raise CastSessionError(
                    f"cast handshake reply carried invalid {name} {dimension!r}"
                )
        return handshake


class CastSessionError(EversoloApiClientError):
    """A cast session could not be opened, or broke while being read."""


async def read_packet(reader: asyncio.StreamReader) -> CastPacket:
    """Read one framed packet off an open cast socket.

    A pure function of the reader, independent of :class:`CastSession` — so a test can exercise
    the framing against any :class:`asyncio.StreamReader`, real socket or in-memory, without
    standing up a session at all.
    """
    try:
        (length,) = struct.unpack(">i", await reader.readexactly(_LENGTH_PREFIX_BYTES))
        # Equal to the header size is a valid, real shape — an ``END`` marker with no H.264
        # payload attached, say — only a length that can't even hold the fixed header is broken.
        if length < _PAYLOAD_HEADER_BYTES or length > _MAX_PACKET_BYTES:
            raise CastSessionError(
                f"cast socket sent an impossible frame length {length}"
            )
        payload = await reader.readexactly(length)
    except asyncio.IncompleteReadError as exception:
        raise CastSessionError("cast socket closed mid-frame") from exception

    try:
        packet_type = PacketType(payload[0])
        packet_flag = PacketFlag(payload[1])
    except ValueError as exception:
        # An unknown type or flag is a protocol violation, not a crash: raise
        # the session error every reader already handles, not a bare ValueError.
        raise CastSessionError(
            f"cast socket sent an unknown packet type/flag {payload[0]}/{payload[1]}"
        ) from exception

    return CastPacket(
        type=packet_type,
        flag=packet_flag,
        pts=int.from_bytes(payload[2:10], "big", signed=True),
        data=payload[_PAYLOAD_HEADER_BYTES:],
    )


class CastSession:
    """One open cast-mode session: the handshake, plus the socket it allocated.

    An async context manager so the socket and the device-side session are always torn down
    together — on the happy path and on failure alike (#38's "does not leak sockets" acceptance
    criterion). Teardown is best-effort: a stop call that fails is logged and swallowed, not
    raised, since the device frees the port on socket close regardless (verified live,
    RESEARCH.md) and a caller already handling one failure should not be handed a second.
    """

    def __init__(self, client: EversoloApiClient) -> None:
        """Bind this session to the API client it will open the handshake through."""
        self._client = client
        self.handshake: CastHandshake | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    async def __aenter__(self) -> Self:
        """Open the handshake, then connect the socket it allocated."""
        payload = await self._client.async_start_cast_session()
        self.handshake = CastHandshake.from_payload(payload, self._client.host)
        # Always connect to the configured streamer host rather than trusting an
        # arbitrary IP returned in the handshake payload (prevents LAN SSRF).
        target_host = self._client.host
        try:
            async with asyncio.timeout(_CONNECT_TIMEOUT_SECONDS):
                self._reader, self._writer = await asyncio.open_connection(
                    target_host, self.handshake.port
                )
        except (OSError, TimeoutError) as exception:
            await self._async_stop_device_session()
            raise CastSessionError(
                f"could not connect to cast socket {target_host}:{self.handshake.port}"
            ) from exception
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        """Close the socket, then tear down the device-side session."""
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(OSError):
                await self._writer.wait_closed()
        await self._async_stop_device_session()

    async def _async_stop_device_session(self) -> None:
        """Call the teardown endpoint, if the handshake ever landed."""
        if self.handshake is None:
            return
        try:
            await self._client.async_stop_cast_session(self.handshake.port)
        except EversoloApiClientError:
            LOGGER.debug(
                "cast session teardown for port %s did not confirm", self.handshake.port
            )

    async def read_packet(self) -> CastPacket:
        """Read the next framed packet from the open socket."""
        if self._reader is None:
            raise CastSessionError("read_packet called outside an open session")
        return await read_packet(self._reader)

    def validate_point(self, x: int, y: int) -> None:
        """Check one point against the session's live stream bounds (#41).

        Extracted from :meth:`async_tap` so a caller running a *sequence* of
        writes can validate every point up front — before anything is sent —
        and fail atomically instead of landing half of it. Raises
        :class:`CastCoordinateError` when the point lies outside the bounds.
        """
        if self._writer is None or self.handshake is None:
            raise CastSessionError("validate_point called outside an open session")
        width = self.handshake.video_width
        height = self.handshake.video_height
        if not (0 <= x < width and 0 <= y < height):
            raise CastCoordinateError(
                f"Tap coordinates ({x}, {y}) are outside the {width}x{height} stream bounds"
            )

    async def async_tap(self, x: int, y: int) -> None:
        """Inject a single finger tap (DOWN then UP) at stream coordinates ``(x, y)`` (#40).

        Coordinates are validated against the handshake's live stream dimensions
        (``video_width`` x ``video_height``) rather than hardcoded, so any model's
        stream resolution is honoured automatically. Only ever called as the direct
        result of an explicit user action — never from polling or streaming.
        """
        self.validate_point(x, y)
        try:
            self._writer.write(encode_touch_event(TouchAction.DOWN, x, y))
            self._writer.write(encode_touch_event(TouchAction.UP, x, y))
            async with asyncio.timeout(_CONNECT_TIMEOUT_SECONDS):
                await self._writer.drain()
        except (OSError, TimeoutError) as exception:
            raise CastSessionError(
                f"could not send tap ({x}, {y}) over cast socket"
            ) from exception
