"""
Seamless Wi-Fi / USB-Hotspot UDP transport with mDNS/Zeroconf auto-discovery.

The PC Bridge advertises `_ps5ctrl._udp.local.` on the local network so the
iPhone app discovers and connects automatically with zero IP configuration.
"""

from __future__ import annotations

import asyncio
import logging
import socket
from typing import Callable, Optional

from .protocol import (
    DEFAULT_UDP_PORT,
    DecodedFrame,
    GamepadMode,
    HandshakeFrame,
    TransportType,
    decode_frame,
)

logger = logging.getLogger(__name__)

SERVICE_TYPE = "_ps5ctrl._udp.local."


def _get_local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


class _UDPProtocol(asyncio.DatagramProtocol):
    def __init__(self, owner: "WiFiUDPTransport") -> None:
        self._owner = owner

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self._owner._handle_datagram(data, addr)


class WiFiUDPTransport:
    """Low-latency UDP server + Zeroconf advertisement for seamless LAN pairing."""

    def __init__(
        self,
        on_frame: Callable[[DecodedFrame, TransportType], None],
        on_connected: Callable[[TransportType, str], None],
        on_disconnected: Callable[[TransportType], None],
        port: int = DEFAULT_UDP_PORT,
        gamepad_mode: GamepadMode = GamepadMode.XBOX360,
        enable_mdns: bool = True,
    ) -> None:
        self._on_frame = on_frame
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected
        self.port = port
        self._gamepad_mode = gamepad_mode
        self._enable_mdns = enable_mdns

        self._transport: Optional[asyncio.DatagramTransport] = None
        self._peer_addr: Optional[tuple[str, int]] = None
        self._last_seen_ts: float = 0.0
        self._zeroconf = None
        self._service_info = None
        self._watchdog_task: Optional[asyncio.Task] = None
        self._running = False

    @property
    def is_connected(self) -> bool:
        return self._peer_addr is not None

    @property
    def bound_port(self) -> int:
        if self._transport is None:
            return self.port
        sock = self._transport.get_extra_info("socket")
        if sock is not None:
            return int(sock.getsockname()[1])
        return self.port

    async def start(self) -> None:
        self._running = True
        loop = asyncio.get_running_loop()
        self._transport, _ = await loop.create_datagram_endpoint(
            lambda: _UDPProtocol(self),
            local_addr=("0.0.0.0", self.port),
        )
        if self._enable_mdns:
            self._start_mdns()
        self._watchdog_task = asyncio.create_task(self._peer_watchdog(), name="wifi-watchdog")
        logger.info("Wi-Fi UDP transport listening on 0.0.0.0:%d", self.bound_port)

    async def stop(self) -> None:
        self._running = False
        if self._watchdog_task is not None:
            self._watchdog_task.cancel()
            try:
                await self._watchdog_task
            except asyncio.CancelledError:
                pass
            self._watchdog_task = None

        self._stop_mdns()
        if self._transport is not None:
            self._transport.close()
            self._transport = None
        self._peer_addr = None

    async def send(self, data: bytes) -> bool:
        if self._transport is None or self._peer_addr is None:
            return False
        try:
            self._transport.sendto(data, self._peer_addr)
            return True
        except Exception:
            return False

    def _handle_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        frame = decode_frame(data)
        if frame is None:
            return

        loop = asyncio.get_running_loop()
        self._last_seen_ts = loop.time()

        was_connected = self._peer_addr is not None
        prev_addr = self._peer_addr
        self._peer_addr = addr

        if not was_connected or prev_addr != addr:
            self._on_connected(TransportType.WIFI, f"Wi-Fi ({addr[0]}:{addr[1]})")

        if isinstance(frame, HandshakeFrame) and frame.is_ack == 0:
            # Echo handshake ack immediately for RTT measurement
            ack = HandshakeFrame(
                timestamp_ms=frame.timestamp_ms,
                role=2,
                transport=TransportType.WIFI,
                is_ack=1,
                gamepad_mode=int(self._gamepad_mode),
            ).encode()
            if self._transport is not None:
                self._transport.sendto(ack, addr)

        self._on_frame(frame, TransportType.WIFI)

    async def _peer_watchdog(self) -> None:
        loop = asyncio.get_running_loop()
        while self._running:
            await asyncio.sleep(1.5)
            if self._peer_addr is not None and (loop.time() - self._last_seen_ts) > 5.0:
                self._peer_addr = None
                self._on_disconnected(TransportType.WIFI)

    def _start_mdns(self) -> None:
        try:
            from zeroconf import ServiceInfo, Zeroconf  # type: ignore

            hostname = socket.gethostname()
            ip = _get_local_ip()
            self._zeroconf = Zeroconf()
            self._service_info = ServiceInfo(
                SERVICE_TYPE,
                f"PS5ControllerPC-{hostname}.{SERVICE_TYPE}",
                addresses=[socket.inet_aton(ip)],
                port=self.bound_port,
                properties={"ver": "1", "host": hostname},
                server=f"{hostname}.local.",
            )
            self._zeroconf.register_service(self._service_info)
            logger.info("mDNS service registered: %s -> %s:%d", SERVICE_TYPE, ip, self.bound_port)
        except Exception as exc:
            logger.info("mDNS/Zeroconf unavailable (%s); direct UDP still works.", exc)

    def _stop_mdns(self) -> None:
        if self._zeroconf is not None:
            try:
                if self._service_info is not None:
                    self._zeroconf.unregister_service(self._service_info)
                self._zeroconf.close()
            except Exception:
                pass
            self._zeroconf = None
            self._service_info = None
