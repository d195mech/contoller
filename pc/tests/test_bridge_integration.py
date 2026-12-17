"""End-to-end integration test: iPhone UDP client -> Bridge -> Virtual Gamepad -> Game Rumble -> iPhone."""

import asyncio
import socket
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
from controller_bridge.usb_transport import _encode_plist_packet
from controller_bridge.virtual_gamepad import MockGamepadBackend


class TestBridgeIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_bidirectional_udp_input_and_game_rumble(self) -> None:
        server = ControllerBridgeServer(
            gamepad_mode=GamepadMode.XBOX360,
            mock_gamepad=True,
            enable_usb=False,
            enable_ble=False,
            enable_wifi=True,
            udp_port=0,  # OS assigns ephemeral free port
            enable_mdns=False,
        )
        await server.start()
        try:
            assert server.wifi_transport is not None
            port = server.wifi_transport.bound_port

            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(2.0)
            sock.bind(("127.0.0.1", 0))

            # 1. iPhone sends Handshake
            hello = HandshakeFrame(
                timestamp_ms=1010,
                role=1,
                transport=TransportType.WIFI,
                is_ack=0,
            )
            sock.sendto(hello.encode(), ("127.0.0.1", port))

            # Expect Handshake Ack
            ack_data, _ = await asyncio.to_thread(sock.recvfrom, 1024)
            ack = decode_frame(ack_data)
            self.assertIsInstance(ack, HandshakeFrame)
            assert isinstance(ack, HandshakeFrame)
            self.assertEqual(ack.is_ack, 1)
            self.assertEqual(ack.timestamp_ms, 1010)

            # 2. iPhone sends PS5 controller input (steering left + R2 gas)
            inp = InputFrame(
                seq=7,
                buttons=int(ButtonMask.CROSS | ButtonMask.R2_DIGITAL),
                lx=-18000,
                ly=0,
                r2=240,
            )
            sock.sendto(inp.encode(), ("127.0.0.1", port))
            await asyncio.sleep(0.05)

            mock_pad = server.gamepad
            assert isinstance(mock_pad, MockGamepadBackend)
            self.assertIsNotNone(mock_pad.last_input)
            assert mock_pad.last_input is not None
            self.assertEqual(mock_pad.last_input.lx, -18000)
            self.assertEqual(mock_pad.last_input.r2, 240)

            # 3. PC Game (e.g. Asphalt 8) enables vibration & sends road rumble
            mock_pad.simulate_game_rumble(large_motor=95, small_motor=155)
            haptic_data, _ = await asyncio.to_thread(sock.recvfrom, 1024)
            haptic = decode_frame(haptic_data)
            self.assertIsInstance(haptic, HapticFrame)
            assert isinstance(haptic, HapticFrame)
            self.assertEqual(haptic.large_motor, 95)
            self.assertEqual(haptic.small_motor, 155)
            self.assertTrue(haptic.flags & HapticFlags.GAME_VIBRATION_ACTIVE)

            # 4. PC Game turns vibration OFF -> iPhone receives 0,0 immediately
            mock_pad.simulate_game_rumble(large_motor=0, small_motor=0)
            off_data, _ = await asyncio.to_thread(sock.recvfrom, 1024)
            off_frame = decode_frame(off_data)
            self.assertIsInstance(off_frame, HapticFrame)
            assert isinstance(off_frame, HapticFrame)
            self.assertEqual(off_frame.large_motor, 0)
            self.assertEqual(off_frame.small_motor, 0)
            self.assertFalse(off_frame.flags & HapticFlags.GAME_VIBRATION_ACTIVE)

            sock.close()
        finally:
            await server.stop()

    async def test_transport_priority_usb_over_wifi_and_usbmux_plist(self) -> None:
        pkt = _encode_plist_packet({"MessageType": "ListDevices"}, tag=1)
        self.assertGreater(len(pkt), 16)
        self.assertIn(b"ListDevices", pkt)

        server = ControllerBridgeServer(
            mock_gamepad=True,
            enable_usb=False,
            enable_ble=False,
            enable_wifi=False,
        )
        await server.start()
        try:
            server._handle_connected(TransportType.WIFI, "Wi-Fi Test")
            self.assertEqual(server.active_transport, TransportType.WIFI)

            server._handle_connected(TransportType.USB, "USB Test")
            self.assertEqual(server.active_transport, TransportType.USB)

            server._handle_disconnected(TransportType.USB)
            self.assertEqual(server.active_transport, TransportType.WIFI)
        finally:
            await server.stop()


if __name__ == "__main__":
    unittest.main()
