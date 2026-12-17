"""Tests for binary wire protocol encoding, decoding, and TCP stream framing."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controller_bridge.protocol import (
    ButtonMask,
    GamepadMode,
    HandshakeFrame,
    HapticFlags,
    HapticFrame,
    InputFrame,
    StreamFrameDecoder,
    TransportType,
    decode_frame,
)


class TestProtocol(unittest.TestCase):
    def test_input_frame_roundtrip(self) -> None:
        frame = InputFrame(
            seq=42,
            buttons=int(ButtonMask.CROSS | ButtonMask.R2_DIGITAL | ButtonMask.DPAD_UP),
            lx=-16384,
            ly=32767,
            rx=12000,
            ry=-32768,
            l2=128,
            r2=255,
            touch_x=200,
            touch_y=55,
        )
        encoded = frame.encode()
        self.assertEqual(len(encoded), 24)
        decoded = decode_frame(encoded)
        self.assertEqual(decoded, frame)

    def test_input_frame_clamping(self) -> None:
        frame = InputFrame(lx=-99999, ly=99999, l2=-10, r2=500)
        decoded = InputFrame.decode(frame.encode())
        self.assertEqual(decoded.lx, -32768)
        self.assertEqual(decoded.ly, 32767)
        self.assertEqual(decoded.l2, 0)
        self.assertEqual(decoded.r2, 255)

    def test_haptic_frame_roundtrip(self) -> None:
        frame = HapticFrame(
            seq=99,
            large_motor=180,
            small_motor=240,
            flags=int(HapticFlags.GAME_VIBRATION_ACTIVE | HapticFlags.TRANSIENT_SPIKE),
            led_r=10,
            led_g=200,
            led_b=255,
            timestamp_ms=65000,
        )
        encoded = frame.encode()
        self.assertEqual(len(encoded), 16)
        decoded = decode_frame(encoded)
        self.assertEqual(decoded, frame)

    def test_handshake_frame_roundtrip(self) -> None:
        frame = HandshakeFrame(
            timestamp_ms=1234567,
            role=1,
            transport=TransportType.USB,
            is_ack=1,
            gamepad_mode=GamepadMode.DUALSHOCK4,
        )
        encoded = frame.encode()
        self.assertEqual(len(encoded), 16)
        decoded = decode_frame(encoded)
        self.assertEqual(decoded, frame)

    def test_stream_decoder_split_and_coalesced(self) -> None:
        f1 = InputFrame(seq=1, buttons=int(ButtonMask.TRIANGLE), lx=100, ly=-200)
        f2 = HapticFrame(seq=2, large_motor=120, small_motor=90, flags=int(HapticFlags.GAME_VIBRATION_ACTIVE))
        f3 = HandshakeFrame(timestamp_ms=777, role=1, transport=TransportType.USB)

        combined = b"noise" + f1.encode() + f2.encode() + f3.encode()
        decoder = StreamFrameDecoder()

        out = []
        # Feed 3 bytes at a time to test fragmentation across magic/payload boundaries
        for i in range(0, len(combined), 3):
            out.extend(decoder.feed(combined[i : i + 3]))

        self.assertEqual(out, [f1, f2, f3])


if __name__ == "__main__":
    unittest.main()
