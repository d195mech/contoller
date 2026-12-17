"""Processes PC game force-feedback callbacks into tuned iPhone HapticFrames."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, Optional

from .protocol import HapticFlags, HapticFrame


@dataclass(slots=True)
class HapticTelemetry:
    large_motor: int = 0
    small_motor: int = 0
    active: bool = False
    transient_spike: bool = False
    last_update_ts: float = 0.0
    frames_sent: int = 0


class HapticProcessor:
    """
    Converts raw XInput/DualShock motor reports from PC games into throttled,
    spike-aware HapticFrames for iPhone CoreHaptics.

    Key behaviors:
    - Never invents button-click vibration: only forwards what the PC game sends.
    - Detects sudden motor jumps (collisions, gear shifts, curbs) and tags
      `HapticFlags.TRANSIENT_SPIKE` so iPhone fires a crisp CoreHaptics transient
      on top of the continuous engine/road rumble.
    - Ensures transitions to (0, 0) (e.g., when user turns vibration OFF in game
      settings or car stops) are transmitted immediately without throttling.
    """

    def __init__(
        self,
        min_interval_sec: float = 1.0 / 90.0,
        spike_delta_threshold: int = 42,
        watchdog_timeout_sec: float = 1.5,
    ) -> None:
        self.min_interval_sec = min_interval_sec
        self.spike_delta_threshold = spike_delta_threshold
        self.watchdog_timeout_sec = watchdog_timeout_sec

        self._seq: int = 0
        self._last_sent_ts: float = 0.0
        self._last_large: int = 0
        self._last_small: int = 0
        self._last_led: tuple[int, int, int] = (0, 112, 255)
        self.telemetry = HapticTelemetry()

    def process_game_rumble(
        self,
        large_motor: int,
        small_motor: int,
        led_rgb: Optional[tuple[int, int, int]] = None,
        test_mode: bool = False,
        now: Optional[float] = None,
    ) -> Optional[HapticFrame]:
        """Build a HapticFrame if the change warrants transmission, else None."""
        now_ts = time.monotonic() if now is None else now
        large = max(0, min(255, int(large_motor)))
        small = max(0, min(255, int(small_motor)))
        rgb = led_rgb if led_rgb is not None else self._last_led
        self._last_led = rgb

        is_zero = (large == 0 and small == 0)
        was_nonzero = (self._last_large > 0 or self._last_small > 0)

        # Always emit immediately when turning off, turning on, or hitting a large delta
        delta_large = large - self._last_large
        delta_small = small - self._last_small
        turning_off = is_zero and was_nonzero
        turning_on = (not is_zero) and (not was_nonzero)
        spike = (delta_small >= self.spike_delta_threshold) or (delta_large >= self.spike_delta_threshold + 16)

        if not (turning_off or turning_on or spike):
            if (now_ts - self._last_sent_ts) < self.min_interval_sec:
                return None
            if is_zero and not was_nonzero:
                return None

        self._seq += 1
        self._last_sent_ts = now_ts
        self._last_large = large
        self._last_small = small

        flags = HapticFlags.NONE
        if not is_zero:
            flags |= HapticFlags.GAME_VIBRATION_ACTIVE
        if spike:
            flags |= HapticFlags.TRANSIENT_SPIKE
        if test_mode:
            flags |= HapticFlags.TEST_PATTERN_MODE

        self.telemetry.large_motor = large
        self.telemetry.small_motor = small
        self.telemetry.active = not is_zero
        self.telemetry.transient_spike = spike
        self.telemetry.last_update_ts = now_ts
        self.telemetry.frames_sent += 1

        return HapticFrame(
            seq=self._seq,
            large_motor=large,
            small_motor=small,
            flags=int(flags),
            led_r=rgb[0],
            led_g=rgb[1],
            led_b=rgb[2],
            timestamp_ms=int(now_ts * 1000) & 0xFFFF,
        )

    def check_watchdog(self, now: Optional[float] = None) -> Optional[HapticFrame]:
        """
        If a game crashed or closed while motors were active without sending (0,0),
        return a zeroing HapticFrame after `watchdog_timeout_sec` has elapsed?
        Note: Real XInput games send continuous updates while vibrating or send (0,0)
        when stopped. Watchdog only clears stuck rumble if no update arrived for
        `watchdog_timeout_sec` (default 1.5s) AND we aren't actively receiving frames.
        """
        now_ts = time.monotonic() if now is None else now
        if (self._last_large > 0 or self._last_small > 0) and (
            (now_ts - self.telemetry.last_update_ts) >= self.watchdog_timeout_sec
        ):
            return self.process_game_rumble(0, 0, now=now_ts)
        return None


def sample_asphalt_road_pattern(pattern_name: str, elapsed_sec: float) -> tuple[int, int, tuple[int, int, int]]:
    """
    Generates realistic Asphalt 8-style force-feedback motor curves for testing
    the iPhone CoreHaptics engine without needing a game open.
    Returns (large_motor, small_motor, led_rgb).
    """
    t = max(0.0, elapsed_sec)
    if pattern_name == "smooth_asphalt":
        # Subtle low-frequency engine purr + light asphalt micro-texture
        large = int(42 + 12 * math.sin(t * 9.0))
        small = int(28 + 10 * math.sin(t * 27.0))
        return large, small, (0, 140, 255)

    if pattern_name == "cobblestone":
        # Rhythmic tire thumps over rough bricks/cobbles
        pulse = max(0.0, math.sin(t * 24.0))
        large = int(75 + 95 * pulse)
        small = int(50 + 130 * (pulse ** 2))
        return large, small, (255, 165, 0)

    if pattern_name == "drift_skid":
        # High-frequency tire chatter + steady chassis load
        chatter = 0.5 + 0.5 * math.sin(t * 48.0)
        large = 115
        small = int(125 + 115 * chatter)
        return large, small, (255, 60, 180)

    if pattern_name == "nitro_boost":
        # Deep building roar + sharp turbine whine
        ramp = min(1.0, t / 0.6)
        large = int(150 * ramp + 45 * math.sin(t * 32.0))
        small = int(160 * ramp + 50 * math.cos(t * 60.0))
        return min(255, large), min(255, small), (0, 230, 255)

    if pattern_name == "crash_impact":
        # Sharp initial shockwave decaying over 0.6s
        decay = math.exp(-t * 6.5)
        large = int(255 * decay)
        small = int(245 * decay)
        return large, small, (255, 30, 30)

    return 0, 0, (0, 112, 255)
