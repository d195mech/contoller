"""Tests for HapticProcessor game-tuned vibration logic."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controller_bridge.haptic_processor import HapticProcessor, sample_asphalt_road_pattern
from controller_bridge.protocol import HapticFlags


class TestHapticProcessor(unittest.TestCase):
    def test_immediate_on_and_off_transitions(self) -> None:
        proc = HapticProcessor(min_interval_sec=0.05)

        # Idle zero produces nothing
        self.assertIsNone(proc.process_game_rumble(0, 0, now=1.0))

        # Game turns vibration ON -> immediate frame
        f1 = proc.process_game_rumble(60, 40, now=1.001)
        self.assertIsNotNone(f1)
        assert f1 is not None
        self.assertTrue(f1.flags & HapticFlags.GAME_VIBRATION_ACTIVE)

        # Tiny update within throttle window -> throttled
        self.assertIsNone(proc.process_game_rumble(62, 41, now=1.010))

        # Game turns vibration OFF (0, 0) -> MUST transmit immediately even within throttle window
        f_off = proc.process_game_rumble(0, 0, now=1.015)
        self.assertIsNotNone(f_off)
        assert f_off is not None
        self.assertEqual(f_off.large_motor, 0)
        self.assertEqual(f_off.small_motor, 0)
        self.assertFalse(f_off.flags & HapticFlags.GAME_VIBRATION_ACTIVE)

    def test_transient_spike_detection(self) -> None:
        proc = HapticProcessor(min_interval_sec=0.1, spike_delta_threshold=40)
        proc.process_game_rumble(50, 30, now=1.0)

        # Sudden crash/curb jump in small_motor (+150) triggers TRANSIENT_SPIKE immediately
        spike_frame = proc.process_game_rumble(140, 180, now=1.005)
        self.assertIsNotNone(spike_frame)
        assert spike_frame is not None
        self.assertTrue(spike_frame.flags & HapticFlags.TRANSIENT_SPIKE)

    def test_watchdog_clears_stuck_vibration(self) -> None:
        proc = HapticProcessor(watchdog_timeout_sec=1.0)
        proc.process_game_rumble(100, 80, now=10.0)
        self.assertIsNone(proc.check_watchdog(now=10.5))
        cleared = proc.check_watchdog(now=11.1)
        self.assertIsNotNone(cleared)
        assert cleared is not None
        self.assertEqual(cleared.large_motor, 0)
        self.assertEqual(cleared.small_motor, 0)

    def test_asphalt_road_patterns_produce_distinct_signatures(self) -> None:
        smooth_l, smooth_s, _ = sample_asphalt_road_pattern("smooth_asphalt", 0.25)
        crash_l, crash_s, _ = sample_asphalt_road_pattern("crash_impact", 0.01)
        self.assertGreater(smooth_l, 0)
        self.assertGreater(smooth_s, 0)
        self.assertGreater(crash_l, smooth_l)
        self.assertGreater(crash_s, smooth_s)


if __name__ == "__main__":
    unittest.main()
