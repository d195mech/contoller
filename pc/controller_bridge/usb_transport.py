"""
Pure-Python Apple usbmuxd USB transport (Windows / macOS / Linux).

Connects to Apple Mobile Device Service (AMDS) on 127.0.0.1:27015 (installed
with iTunes / Apple Devices on Windows) and opens a low-latency (<2ms) TCP
tunnel over the Lightning/USB-C cable to port 51789 on the connected iPhone.
"""

from __future__ import annotations

import asyncio
import logging
import plistlib
import socket
import struct
import sys
from typing import Callable, Optional

from .protocol import (
    DEFAULT_USB_TCP_PORT,
    DecodedFrame,
    GamepadMode,
    HandshakeFrame,
    StreamFrameDecoder,
    TransportType,
)

logger = logging.getLogger(__name__)

USBMUXD_HOST = "127.0.0.1"
USBMUXD_PORT = 27015
USBMUXD_UNIX_PATH = "/var/run/usbmuxd"

_MUX_HDR = struct.Struct("<IIII")  # length, version, message, tag
_VERSION_PLIST = 1
_MSG_PLIST = 8


def _encode_plist_packet(payload: dict, tag: int) -> bytes:
    body = plistlib.dumps(payload, fmt=plistlib.FMT_XML)
    header = _MUX_HDR.pack(_MUX_HDR.size + len(body), _VERSION_PLIST, _MSG_PLIST, tag)
    return header + body


async def _read_plist_packet(reader: asyncio.StreamReader) -> tuple[int, dict]:
    hdr_bytes = await reader.readexactly(_MUX_HDR.size)
    length, version, msg, tag = _MUX_HDR.unpack(hdr_bytes)
    body_len = length - _MUX_HDR.size
    body = await reader.readexactly(body_len)
    if version == _VERSION_PLIST and msg == _MSG_PLIST:
        return tag, plistlib.loads(body)
    return tag, {}


class USBUsbmuxTransport:
    """Monitors USB-connected iPhones via usbmuxd and streams frames over cable."""

    def __init__(
        self,
        on_frame: Callable[[DecodedFrame, TransportType], None],
        on_connected: Callable[[TransportType, str], None],
        on_disconnected: Callable[[TransportType], None],
        target_port: int = DEFAULT_USB_TCP_PORT,
        gamepad_mode: GamepadMode = GamepadMode.XBOX360,
    ) -> None:
        self._on_frame = on_frame
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected
        self._target_port = target_port
        self._gamepad_mode = gamepad_mode

        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._device_label: str = ""
        self._usbmux_available: bool = True

    @property
    def is_connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._monitor_loop(), name="usb-usbmux-loop")

    async def stop(self) -> None:
        self._running = False
        await self._close_active()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def send(self, data: bytes) -> bool:
        writer = self._writer
        if writer is None or writer.is_closing():
            return False
        try:
            writer.write(data)
            await writer.drain()
            return True
        except Exception:
            await self._close_active()
            return False

    async def _open_usbmux(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        if sys.platform in ("win32", "cygwin", "darwin"):
            return await asyncio.open_connection(USBMUXD_HOST, USBMUXD_PORT)
        return await asyncio.open_unix_connection(USBMUXD_UNIX_PATH)

    async def _close_active(self) -> None:
        if self._writer is not None:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None
            self._on_disconnected(TransportType.USB)

    async def _list_devices(self) -> list[dict]:
        reader, writer = await self._open_usbmux()
        try:
            writer.write(_encode_plist_packet({"MessageType": "ListDevices", "ClientVersionString": "PS5Bridge", "ProgName": "PS5Bridge"}, tag=1))
            await writer.drain()
            _, resp = await asyncio.wait_for(_read_plist_packet(reader), timeout=2.0)
            return resp.get("DeviceList", [])
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def _connect_device_port(self, device_id: int) -> Optional[tuple[asyncio.StreamReader, asyncio.StreamWriter]]:
        reader, writer = await self._open_usbmux()
        try:
            # usbmuxd expects PortNumber in network byte order (big-endian uint16)
            port_nbo = socket.htons(self._target_port)
            req = {
                "MessageType": "Connect",
                "ClientVersionString": "PS5Bridge",
                "ProgName": "PS5Bridge",
                "DeviceID": int(device_id),
                "PortNumber": port_nbo,
            }
            writer.write(_encode_plist_packet(req, tag=2))
            await writer.drain()
            _, resp = await asyncio.wait_for(_read_plist_packet(reader), timeout=2.0)
            if resp.get("MessageType") == "Result" and resp.get("Number", -1) == 0:
                return reader, writer
            writer.close()
            return None
        except Exception:
            writer.close()
            return None

    async def _monitor_loop(self) -> None:
        logged_unavailable = False
        while self._running:
            try:
                devices = await self._list_devices()
                if not self._usbmux_available:
                    self._usbmux_available = True
                logged_unavailable = False

                usb_devices = [
                    d for d in devices
                    if d.get("Properties", {}).get("ConnectionType") == "USB"
                ]
                if not usb_devices:
                    await asyncio.sleep(1.0)
                    continue

                for dev in usb_devices:
                    if not self._running:
                        break
                    props = dev.get("Properties", {})
                    dev_id = props.get("DeviceID")
                    serial = props.get("SerialNumber", f"dev-{dev_id}")
                    if dev_id is None:
                        continue

                    conn = await self._connect_device_port(dev_id)
                    if conn is None:
                        continue

                    reader, writer = conn
                    self._writer = writer
                    self._device_label = f"USB ({serial[:8]})"
                    self._on_connected(TransportType.USB, self._device_label)
                    logger.info("Connected to iPhone over USB cable: %s", serial)

                    # Send initial handshake
                    hello = HandshakeFrame(
                        timestamp_ms=0,
                        role=2,
                        transport=TransportType.USB,
                        is_ack=0,
                        gamepad_mode=int(self._gamepad_mode),
                    )
                    await self.send(hello.encode())
                    await self._stream_loop(reader)
                    await self._close_active()

                await asyncio.sleep(0.8)

            except (ConnectionRefusedError, FileNotFoundError, OSError):
                self._usbmux_available = False
                if not logged_unavailable:
                    logger.info(
                        "usbmuxd not detected on %s:%d (install Apple Devices / iTunes for USB cable mode; Wi-Fi & BLE still active).",
                        USBMUXD_HOST,
                        USBMUXD_PORT,
                    )
                    logged_unavailable = True
                await asyncio.sleep(3.0)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("USB monitor cycle error: %s", exc)
                await self._close_active()
                await asyncio.sleep(1.5)

    async def _stream_loop(self, reader: asyncio.StreamReader) -> None:
        decoder = StreamFrameDecoder()
        while self._running and self._writer is not None:
            try:
                chunk = await asyncio.wait_for(reader.read(4096), timeout=5.0)
                if not chunk:
                    break
                for frame in decoder.feed(chunk):
                    self._on_frame(frame, TransportType.USB)
            except asyncio.TimeoutError:
                # Send keepalive handshake to verify cable link
                ok = await self.send(
                    HandshakeFrame(
                        timestamp_ms=0,
                        role=2,
                        transport=TransportType.USB,
                        is_ack=0,
                        gamepad_mode=int(self._gamepad_mode),
                    ).encode()
                )
                if not ok:
                    break
            except Exception:
                break
