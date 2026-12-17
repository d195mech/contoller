"""
Pure-Python HTTP + RFC 6455 WebSocket transport serving the iPhone PS5 Web Controller.

Serves static files from `web/` and upgrades `/ws` to a low-latency binary
WebSocket carrying the exact same 16/24-byte PS5 protocol frames.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import mimetypes
import socket
import struct
from pathlib import Path
from typing import Callable, Optional

from .protocol import (
    DecodedFrame,
    GamepadMode,
    HandshakeFrame,
    TransportType,
    decode_frame,
)

logger = logging.getLogger(__name__)

DEFAULT_WEB_PORT = 8080
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_DEFAULT_WEB_ROOT = Path(__file__).resolve().parents[2] / "web"

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("image/svg+xml", ".svg")


def get_lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        primary = sock.getsockname()[0]
        sock.close()
        if primary and not primary.startswith("127."):
            ips.append(primary)
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips or ["127.0.0.1"]


def encode_ws_frame(payload: bytes, opcode: int = 0x2) -> bytes:
    """Encode an unmasked server->client WebSocket frame (binary by default)."""
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    return bytes(header) + payload


async def read_ws_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    """Read and unmask a single RFC 6455 WebSocket frame from client."""
    b1, b2 = await reader.readexactly(2)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F

    if length == 126:
        length = struct.unpack("!H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", await reader.readexactly(8))[0]

    mask_key = await reader.readexactly(4) if masked else b""
    payload = await reader.readexactly(length)
    if masked:
        unmasked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        return opcode, unmasked
    return opcode, payload


class WebControllerTransport:
    """HTTP + Binary WebSocket server for iPhone Safari / PWA controller."""

    def __init__(
        self,
        on_frame: Callable[[DecodedFrame, TransportType], None],
        on_connected: Callable[[TransportType, str], None],
        on_disconnected: Callable[[TransportType], None],
        port: int = DEFAULT_WEB_PORT,
        web_root: Optional[Path] = None,
        gamepad_mode: GamepadMode = GamepadMode.XBOX360,
    ) -> None:
        self._on_frame = on_frame
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected
        self.port = port
        self.web_root = (web_root or _DEFAULT_WEB_ROOT).resolve()
        self._gamepad_mode = gamepad_mode

        self._server: Optional[asyncio.AbstractServer] = None
        self._active_writer: Optional[asyncio.StreamWriter] = None
        self._send_lock = asyncio.Lock()

    @property
    def is_connected(self) -> bool:
        return self._active_writer is not None and not self._active_writer.is_closing()

    @property
    def bound_port(self) -> int:
        if self._server and self._server.sockets:
            return int(self._server.sockets[0].getsockname()[1])
        return self.port

    def primary_url(self) -> str:
        ip = get_lan_ips()[0]
        return f"http://{ip}:{self.bound_port}"

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._handle_client,
            host="0.0.0.0",
            port=self.port,
        )
        # Enable TCP_NODELAY on listening socket
        for sock in self._server.sockets or []:
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except Exception:
                pass
        logger.info("iPhone Web Controller ready at %s (WebSocket /ws)", self.primary_url())

    async def stop(self) -> None:
        await self._close_ws()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def send(self, data: bytes) -> bool:
        writer = self._active_writer
        if writer is None or writer.is_closing():
            return False
        async with self._send_lock:
            try:
                writer.write(encode_ws_frame(data, opcode=0x2))
                await writer.drain()
                return True
            except Exception:
                await self._close_ws()
                return False

    async def _close_ws(self) -> None:
        writer = self._active_writer
        self._active_writer = None
        if writer is not None:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            self._on_disconnected(TransportType.WEB)

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        sock = writer.get_extra_info("socket")
        if sock is not None:
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except Exception:
                pass

        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
        except Exception:
            writer.close()
            return

        lines = raw_head.decode("latin-1").split("\r\n")
        if not lines:
            writer.close()
            return

        parts = lines[0].split(" ")
        if len(parts) < 2:
            writer.close()
            return
        method, raw_path = parts[0].upper(), parts[1].split("?")[0]

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        if raw_path == "/ws" and headers.get("upgrade", "").lower() == "websocket":
            await self._upgrade_websocket(reader, writer, headers)
            return

        if method in ("GET", "HEAD"):
            await self._serve_static(writer, raw_path, head_only=(method == "HEAD"))
        else:
            writer.write(b"HTTP/1.1 405 Method Not Allowed\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()

    async def _serve_static(self, writer: asyncio.StreamWriter, raw_path: str, head_only: bool) -> None:
        rel = "index.html" if raw_path in ("", "/") else raw_path.lstrip("/")
        target = (self.web_root / rel).resolve()

        if not str(target).startswith(str(self.web_root)) or not target.is_file():
            body = b"404 Not Found"
            resp = (
                b"HTTP/1.1 404 Not Found\r\n"
                b"Content-Type: text/plain\r\n"
                + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("ascii")
            )
            writer.write(resp + (b"" if head_only else body))
            await writer.drain()
            writer.close()
            return

        data = target.read_bytes()
        mime, _ = mimetypes.guess_type(str(target))
        content_type = mime or "application/octet-stream"
        resp = (
            f"HTTP/1.1 200 OK\r\n"
            f"Content-Type: {content_type}; charset=utf-8\r\n"
            f"Cache-Control: no-cache\r\n"
            f"Content-Length: {len(data)}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        writer.write(resp + (b"" if head_only else data))
        await writer.drain()
        writer.close()

    async def _upgrade_websocket(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        headers: dict[str, str],
    ) -> None:
        ws_key = headers.get("sec-websocket-key")
        if not ws_key:
            writer.close()
            return

        accept_digest = hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
        accept_val = base64.b64encode(accept_digest).decode("ascii")

        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept_val}\r\n\r\n"
        ).encode("ascii")
        writer.write(handshake)
        await writer.drain()

        # Replace previous web session cleanly if user refreshed Safari
        if self._active_writer is not None and self._active_writer is not writer:
            try:
                self._active_writer.close()
            except Exception:
                pass

        self._active_writer = writer
        peer = writer.get_extra_info("peername")
        peer_ip = peer[0] if peer else "iPhone"
        self._on_connected(TransportType.WEB, f"Web ({peer_ip})")

        try:
            while self._active_writer is writer:
                opcode, payload = await read_ws_frame(reader)
                if opcode == 0x8:  # Close
                    break
                if opcode == 0x9:  # Ping -> Pong
                    async with self._send_lock:
                        writer.write(encode_ws_frame(payload, opcode=0xA))
                        await writer.drain()
                    continue
                if opcode in (0x1, 0x2):
                    frame = decode_frame(payload)
                    if frame is None:
                        continue
                    if isinstance(frame, HandshakeFrame) and frame.is_ack == 0:
                        ack = HandshakeFrame(
                            timestamp_ms=frame.timestamp_ms,
                            role=2,
                            transport=TransportType.WEB,
                            is_ack=1,
                            gamepad_mode=int(self._gamepad_mode),
                        ).encode()
                        await self.send(ack)
                    self._on_frame(frame, TransportType.WEB)
        except (asyncio.IncompleteReadError, ConnectionResetError, OSError):
            pass
        finally:
            if self._active_writer is writer:
                await self._close_ws()
            else:
                try:
                    writer.close()
                except Exception:
                    pass
