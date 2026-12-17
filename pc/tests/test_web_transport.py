"""End-to-end tests for HTTP static serving and binary WebSocket PS5 controller flow."""

import asyncio
import base64
import os
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controller_bridge.bridge_server import ControllerBridgeServer
from controller_bridge.protocol import (
    ButtonMask,
    GamepadMode,
    HandshakeFrame,
    HapticFlags,
    HapticFrame,
    InputFrame,
    TransportType,
    decode_frame,
)
from controller_bridge.virtual_gamepad import MockGamepadBackend
from controller_bridge.web_transport import read_ws_frame


def _encode_masked_client_ws(payload: bytes, opcode: int = 0x2) -> bytes:
    mask_key = os.urandom(4)
    length = len(payload)
    header = bytearray([0x80 | opcode])
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", length))
    masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return bytes(header) + mask_key + masked


class TestWebTransport(unittest.IsolatedAsyncioTestCase):
    async def test_http_static_and_binary_websocket_roundtrip(self) -> None:
        server = ControllerBridgeServer(
            gamepad_mode=GamepadMode.XBOX360,
            mock_gamepad=True,
            enable_usb=False,
            enable_ble=False,
            enable_wifi=False,
            enable_web=True,
            web_port=0,
        )
        await server.start()
        try:
            assert server.web_transport is not None
            port = server.web_transport.bound_port

            # 1. HTTP GET / returns index.html
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
            await writer.drain()
            raw_http = await asyncio.wait_for(reader.read(8192), timeout=2.0)
            writer.close()
            self.assertIn(b"200 OK", raw_http)
            self.assertIn(b"PS5 Controller", raw_http)

            # 2. Path traversal blocked
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"GET /../pc/run_bridge.py HTTP/1.1\r\nHost: localhost\r\n\r\n")
            await writer.drain()
            traversal_http = await asyncio.wait_for(reader.read(4096), timeout=2.0)
            writer.close()
            self.assertIn(b"404 Not Found", traversal_http)

            # 3. WebSocket upgrade + binary Handshake + Input + Game Haptics
            ws_reader, ws_writer = await asyncio.open_connection("127.0.0.1", port)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET /ws HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode("ascii")
            ws_writer.write(req)
            await ws_writer.drain()
            resp_head = await asyncio.wait_for(ws_reader.readuntil(b"\r\n\r\n"), timeout=2.0)
            self.assertIn(b"101 Switching Protocols", resp_head)

            # Send Handshake
            hello = HandshakeFrame(timestamp_ms=4321, role=1, transport=TransportType.WEB, is_ack=0)
            ws_writer.write(_encode_masked_client_ws(hello.encode()))
            await ws_writer.drain()

            op, ack_payload = await asyncio.wait_for(read_ws_frame(ws_reader), timeout=2.0)
            self.assertEqual(op, 0x2)
            ack = decode_frame(ack_payload)
            self.assertIsInstance(ack, HandshakeFrame)
            assert isinstance(ack, HandshakeFrame)
            self.assertEqual(ack.is_ack, 1)
            self.assertEqual(ack.timestamp_ms, 4321)

            # Send InputFrame
            inp = InputFrame(seq=11, buttons=int(ButtonMask.TRIANGLE | ButtonMask.R2_DIGITAL), lx=20000, r2=255)
            ws_writer.write(_encode_masked_client_ws(inp.encode()))
            await ws_writer.drain()
            await asyncio.sleep(0.05)

            mock_pad = server.gamepad
            assert isinstance(mock_pad, MockGamepadBackend)
            self.assertIsNotNone(mock_pad.last_input)
            assert mock_pad.last_input is not None
            self.assertEqual(mock_pad.last_input.lx, 20000)
            self.assertEqual(mock_pad.last_input.r2, 255)

            # Simulate PC game turning on road vibration
            mock_pad.simulate_game_rumble(large_motor=110, small_motor=195)
            op_h, haptic_payload = await asyncio.wait_for(read_ws_frame(ws_reader), timeout=2.0)
            self.assertEqual(op_h, 0x2)
            haptic = decode_frame(haptic_payload)
            self.assertIsInstance(haptic, HapticFrame)
            assert isinstance(haptic, HapticFrame)
            self.assertEqual(haptic.large_motor, 110)
            self.assertEqual(haptic.small_motor, 195)
            self.assertTrue(haptic.flags & HapticFlags.GAME_VIBRATION_ACTIVE)

            ws_writer.close()
        finally:
            await server.stop()


if __name__ == "__main__":
    unittest.main()
