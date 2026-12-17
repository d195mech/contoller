"""Tests for virtual gamepad abstraction and rumble feedback capture."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controller_bridge.protocol import ButtonMask, GamepadMode, InputFrame
from controller_bridge.virtual_gamepad import MockGamepadBackend


class TestVirtualGamepad(unittest.TestCase):
    def test_mock_backend_input_and_rumble_callback(self) -> None:
        captured = []
        pad = MockGamepadBackend(mode=GamepadMode.XBOX360)
        pad.start(lambda lm, sm, led: captured.append((lm, sm, led)))

        frame = InputFrame(seq=1, buttons=int(ButtonMask.CROSS | ButtonMask.L1), lx=1234, ly=-5678, r2=200)
        pad.apply_input(frame)
        self.assertEqual(pad.update_count, 1)
        self.assertEqual(pad.last_input, frame)

        pad.simulate_game_rumble(145, 210, 1)
        self.assertEqual(captured, [(145, 210, 1)])

        pad.reset()
        self.assertEqual(pad.last_input, InputFrame())
        pad.close()
        self.assertTrue(pad.closed)


if __name__ == "__main__":
    unittest.main()
