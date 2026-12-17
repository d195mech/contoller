"""Binary wire protocol encoder/decoder matching shared/PROTOCOL.md."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from typing import Optional, Union

PROTOCOL_MAGIC = b"P5"
PROTOCOL_VERSION = 1

DEFAULT_UDP_PORT = 51788
DEFAULT_USB_TCP_PORT = 51789


class MessageType(IntEnum):
    INPUT = 0x01
    HAPTIC = 0x02
    HANDSHAKE = 0x03


class TransportType(IntEnum):
    USB = 1
    BLUETOOTH = 2
    WIFI = 3
    WEB = 4


class GamepadMode(IntEnum):
    XBOX360 = 1
    DUALSHOCK4 = 2


class ButtonMask(IntFlag):
    NONE = 0
    CROSS = 1 << 0
    CIRCLE = 1 << 1
    SQUARE = 1 << 2
    TRIANGLE = 1 << 3
    DPAD_UP = 1 << 4
    DPAD_DOWN = 1 << 5
    DPAD_LEFT = 1 << 6
    DPAD_RIGHT = 1 << 7
    L1 = 1 << 8
    R1 = 1 << 9
    L3 = 1 << 10
    R3 = 1 << 11
    CREATE = 1 << 12
    OPTIONS = 1 << 13
    PS = 1 << 14
    TOUCHPAD_CLICK = 1 << 15
    L2_DIGITAL = 1 << 16
    R2_DIGITAL = 1 << 17
    TOUCHPAD_ACTIVE = 1 << 18


class HapticFlags(IntFlag):
    NONE = 0
    GAME_VIBRATION_ACTIVE = 1 << 0
    TRANSIENT_SPIKE = 1 << 1
    TEST_PATTERN_MODE = 1 << 2


_HEADER_STRUCT = struct.Struct("<2sBB")
_INPUT_STRUCT = struct.Struct("<2sBBIIhhhhBBBB")
_HAPTIC_STRUCT = struct.Struct("<2sBBIBBBBBBH")
_HANDSHAKE_STRUCT = struct.Struct("<2sBBIBBBBI")

FRAME_SIZES = {
    MessageType.INPUT: _INPUT_STRUCT.size,        # 24 bytes
    MessageType.HAPTIC: _HAPTIC_STRUCT.size,      # 16 bytes
    MessageType.HANDSHAKE: _HANDSHAKE_STRUCT.size # 16 bytes
}


def _clamp_int(val: int, low: int, high: int) -> int:
    return low if val < low else (high if val > high else int(val))


@dataclass(slots=True)
class InputFrame:
    seq: int = 0
    buttons: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    l2: int = 0
    r2: int = 0
    touch_x: int = 0
    touch_y: int = 0

    def encode(self) -> bytes:
        return _INPUT_STRUCT.pack(
            PROTOCOL_MAGIC,
            PROTOCOL_VERSION,
            MessageType.INPUT,
            self.seq & 0xFFFFFFFF,
            self.buttons & 0xFFFFFFFF,
            _clamp_int(self.lx, -32768, 32767),
            _clamp_int(self.ly, -32768, 32767),
            _clamp_int(self.rx, -32768, 32767),
            _clamp_int(self.ry, -32768, 32767),
            _clamp_int(self.l2, 0, 255),
            _clamp_int(self.r2, 0, 255),
            _clamp_int(self.touch_x, 0, 255),
            _clamp_int(self.touch_y, 0, 255),
        )

    @classmethod
    def decode(cls, data: bytes) -> "InputFrame":
        if len(data) < _INPUT_STRUCT.size:
            raise ValueError(f"InputFrame too short: {len(data)} bytes")
        magic, ver, mtype, seq, buttons, lx, ly, rx, ry, l2, r2, tx, ty = _INPUT_STRUCT.unpack_from(data)
        if magic != PROTOCOL_MAGIC or ver != PROTOCOL_VERSION or mtype != MessageType.INPUT:
            raise ValueError("Invalid InputFrame header")
        return cls(
            seq=seq,
            buttons=buttons,
            lx=lx,
            ly=ly,
            rx=rx,
            ry=ry,
            l2=l2,
            r2=r2,
            touch_x=tx,
            touch_y=ty,
        )


@dataclass(slots=True)
class HapticFrame:
    seq: int = 0
    large_motor: int = 0
    small_motor: int = 0
    flags: int = 0
    led_r: int = 0
    led_g: int = 112
    led_b: int = 255
    timestamp_ms: int = 0

    def encode(self) -> bytes:
        return _HAPTIC_STRUCT.pack(
            PROTOCOL_MAGIC,
            PROTOCOL_VERSION,
            MessageType.HAPTIC,
            self.seq & 0xFFFFFFFF,
            _clamp_int(self.large_motor, 0, 255),
            _clamp_int(self.small_motor, 0, 255),
            self.flags & 0xFF,
            _clamp_int(self.led_r, 0, 255),
            _clamp_int(self.led_g, 0, 255),
            _clamp_int(self.led_b, 0, 255),
            self.timestamp_ms & 0xFFFF,
        )

    @classmethod
    def decode(cls, data: bytes) -> "HapticFrame":
        if len(data) < _HAPTIC_STRUCT.size:
            raise ValueError(f"HapticFrame too short: {len(data)} bytes")
        magic, ver, mtype, seq, large_m, small_m, flags, lr, lg, lb, ts = _HAPTIC_STRUCT.unpack_from(data)
        if magic != PROTOCOL_MAGIC or ver != PROTOCOL_VERSION or mtype != MessageType.HAPTIC:
            raise ValueError("Invalid HapticFrame header")
        return cls(
            seq=seq,
            large_motor=large_m,
            small_motor=small_m,
            flags=flags,
            led_r=lr,
            led_g=lg,
            led_b=lb,
            timestamp_ms=ts,
        )


@dataclass(slots=True)
class HandshakeFrame:
    timestamp_ms: int = 0
    role: int = 2  # 1 = iPhone, 2 = PC Bridge
    transport: int = TransportType.WIFI
    is_ack: int = 0
    gamepad_mode: int = GamepadMode.XBOX360
    reserved: int = 0

    def encode(self) -> bytes:
        return _HANDSHAKE_STRUCT.pack(
            PROTOCOL_MAGIC,
            PROTOCOL_VERSION,
            MessageType.HANDSHAKE,
            self.timestamp_ms & 0xFFFFFFFF,
            self.role & 0xFF,
            self.transport & 0xFF,
            self.is_ack & 0xFF,
            self.gamepad_mode & 0xFF,
            self.reserved & 0xFFFFFFFF,
        )

    @classmethod
    def decode(cls, data: bytes) -> "HandshakeFrame":
        if len(data) < _HANDSHAKE_STRUCT.size:
            raise ValueError(f"HandshakeFrame too short: {len(data)} bytes")
        magic, ver, mtype, ts, role, transport, is_ack, gp_mode, reserved = _HANDSHAKE_STRUCT.unpack_from(data)
        if magic != PROTOCOL_MAGIC or ver != PROTOCOL_VERSION or mtype != MessageType.HANDSHAKE:
            raise ValueError("Invalid HandshakeFrame header")
        return cls(
            timestamp_ms=ts,
            role=role,
            transport=transport,
            is_ack=is_ack,
            gamepad_mode=gp_mode,
            reserved=reserved,
        )


DecodedFrame = Union[InputFrame, HapticFrame, HandshakeFrame]


def decode_frame(data: bytes) -> Optional[DecodedFrame]:
    """Decode a single datagram frame. Returns None if invalid/incomplete."""
    if len(data) < _HEADER_STRUCT.size:
        return None
    magic, ver, mtype = _HEADER_STRUCT.unpack_from(data)
    if magic != PROTOCOL_MAGIC or ver != PROTOCOL_VERSION:
        return None
    try:
        if mtype == MessageType.INPUT:
            return InputFrame.decode(data)
        if mtype == MessageType.HAPTIC:
            return HapticFrame.decode(data)
        if mtype == MessageType.HANDSHAKE:
            return HandshakeFrame.decode(data)
    except ValueError:
        return None
    return None


class StreamFrameDecoder:
    """Incremental TCP stream decoder for usbmuxd USB connections."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[DecodedFrame]:
        if not chunk:
            return []
        self._buf.extend(chunk)
        frames: list[DecodedFrame] = []

        while len(self._buf) >= _HEADER_STRUCT.size:
            idx = self._buf.find(PROTOCOL_MAGIC)
            if idx < 0:
                # Keep trailing byte if it could be first byte of magic ('P')
                if self._buf.endswith(PROTOCOL_MAGIC[:1]):
                    del self._buf[:-1]
                else:
                    self._buf.clear()
                break
            if idx > 0:
                del self._buf[:idx]
            if len(self._buf) < _HEADER_STRUCT.size:
                break

            _, ver, mtype_raw = _HEADER_STRUCT.unpack_from(self._buf)
            if ver != PROTOCOL_VERSION or mtype_raw not in FRAME_SIZES:
                del self._buf[:1]
                continue

            needed = FRAME_SIZES[MessageType(mtype_raw)]
            if len(self._buf) < needed:
                break

            raw_frame = bytes(self._buf[:needed])
            del self._buf[:needed]
            decoded = decode_frame(raw_frame)
            if decoded is not None:
                frames.append(decoded)

        return frames
