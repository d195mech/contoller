"""Virtual gamepad abstraction (ViGEmBus Xbox 360 / DualShock 4 + Mock backend)."""

from __future__ import annotations

import logging
from typing import Callable, Optional, Protocol

from .protocol import ButtonMask, GamepadMode, InputFrame

logger = logging.getLogger(__name__)

RumbleCallback = Callable[[int, int, int], None]  # (large_motor, small_motor, led_number)


class GamepadBackend(Protocol):
    """Interface for virtual PC controllers with force-feedback capture."""

    mode: GamepadMode

    def start(self, on_rumble: RumbleCallback) -> None: ...
    def apply_input(self, frame: InputFrame) -> None: ...
    def reset(self) -> None: ...
    def close(self) -> None: ...


class MockGamepadBackend:
    """In-memory virtual gamepad used for tests and dry-run mode without ViGEmBus."""

    def __init__(self, mode: GamepadMode = GamepadMode.XBOX360) -> None:
        self.mode = mode
        self._on_rumble: Optional[RumbleCallback] = None
        self.last_input: Optional[InputFrame] = None
        self.update_count: int = 0
        self.closed: bool = False

    def start(self, on_rumble: RumbleCallback) -> None:
        self._on_rumble = on_rumble

    def apply_input(self, frame: InputFrame) -> None:
        self.last_input = frame
        self.update_count += 1

    def reset(self) -> None:
        self.last_input = InputFrame()

    def close(self) -> None:
        self.closed = True
        self._on_rumble = None

    def simulate_game_rumble(self, large_motor: int, small_motor: int, led_number: int = 0) -> None:
        """Simulate Windows XInput/DirectInput sending force feedback from a game."""
        if self._on_rumble is not None:
            self._on_rumble(
                max(0, min(255, int(large_motor))),
                max(0, min(255, int(small_motor))),
                int(led_number),
            )


class ViGEmGamepadBackend:
    """Real Windows virtual controller via ViGEmBus (`vgamepad`)."""

    def __init__(self, mode: GamepadMode = GamepadMode.XBOX360) -> None:
        self.mode = mode
        self._vg = None
        self._pad = None
        self._on_rumble: Optional[RumbleCallback] = None
        self._prev_buttons: int = 0

    def start(self, on_rumble: RumbleCallback) -> None:
        try:
            import vgamepad as vg  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Python package 'vgamepad' is not installed. Run: pip install -r pc/requirements.txt"
            ) from exc

        self._vg = vg
        self._on_rumble = on_rumble

        try:
            if self.mode == GamepadMode.DUALSHOCK4:
                self._pad = vg.VDS4Gamepad()
            else:
                self._pad = vg.VX360Gamepad()
        except Exception as exc:
            raise RuntimeError(
                "Failed to initialize ViGEmBus virtual controller. "
                "Please install ViGEmBus driver on Windows: "
                "https://github.com/nefarius/ViGEmBus/releases"
            ) from exc

        def _notification_cb(client, target, large_motor, small_motor, led_number, user_data):
            if self._on_rumble is not None:
                self._on_rumble(int(large_motor), int(small_motor), int(led_number))

        self._notification_cb = _notification_cb
        self._pad.register_notification(callback_function=self._notification_cb)
        logger.info("Virtual controller online in %s mode", self.mode.name)

    def apply_input(self, frame: InputFrame) -> None:
        if self._pad is None or self._vg is None:
            return

        if self.mode == GamepadMode.DUALSHOCK4:
            self._apply_ds4(frame)
        else:
            self._apply_x360(frame)

        self._pad.update()

    def _apply_x360(self, frame: InputFrame) -> None:
        vg = self._vg
        pad = self._pad
        xusb = vg.XUSB_BUTTON

        mapping = (
            (ButtonMask.CROSS, xusb.XUSB_GAMEPAD_A),
            (ButtonMask.CIRCLE, xusb.XUSB_GAMEPAD_B),
            (ButtonMask.SQUARE, xusb.XUSB_GAMEPAD_X),
            (ButtonMask.TRIANGLE, xusb.XUSB_GAMEPAD_Y),
            (ButtonMask.DPAD_UP, xusb.XUSB_GAMEPAD_DPAD_UP),
            (ButtonMask.DPAD_DOWN, xusb.XUSB_GAMEPAD_DPAD_DOWN),
            (ButtonMask.DPAD_LEFT, xusb.XUSB_GAMEPAD_DPAD_LEFT),
            (ButtonMask.DPAD_RIGHT, xusb.XUSB_GAMEPAD_DPAD_RIGHT),
            (ButtonMask.L1, xusb.XUSB_GAMEPAD_LEFT_SHOULDER),
            (ButtonMask.R1, xusb.XUSB_GAMEPAD_RIGHT_SHOULDER),
            (ButtonMask.L3, xusb.XUSB_GAMEPAD_LEFT_THUMB),
            (ButtonMask.R3, xusb.XUSB_GAMEPAD_RIGHT_THUMB),
            (ButtonMask.CREATE, xusb.XUSB_GAMEPAD_BACK),
            (ButtonMask.OPTIONS, xusb.XUSB_GAMEPAD_START),
            (ButtonMask.PS, xusb.XUSB_GAMEPAD_GUIDE),
        )

        buttons = frame.buttons
        for mask, xbtn in mapping:
            if buttons & mask:
                pad.press_button(button=xbtn)
            else:
                pad.release_button(button=xbtn)

        # Analog triggers (0..255) with digital fallback if user taps L2/R2 button
        l2 = frame.l2 if frame.l2 > 0 else (255 if (buttons & ButtonMask.L2_DIGITAL) else 0)
        r2 = frame.r2 if frame.r2 > 0 else (255 if (buttons & ButtonMask.R2_DIGITAL) else 0)
        pad.left_trigger(value=l2)
        pad.right_trigger(value=r2)

        pad.left_joystick(x_value=frame.lx, y_value=frame.ly)
        pad.right_joystick(x_value=frame.rx, y_value=frame.ry)

    def _apply_ds4(self, frame: InputFrame) -> None:
        vg = self._vg
        pad = self._pad
        ds4 = vg.DS4_BUTTONS
        dpad_enum = vg.DS4_DPAD_DIRECTIONS

        mapping = (
            (ButtonMask.CROSS, ds4.DS4_BUTTON_CROSS),
            (ButtonMask.CIRCLE, ds4.DS4_BUTTON_CIRCLE),
            (ButtonMask.SQUARE, ds4.DS4_BUTTON_SQUARE),
            (ButtonMask.TRIANGLE, ds4.DS4_BUTTON_TRIANGLE),
            (ButtonMask.L1, ds4.DS4_BUTTON_SHOULDER_LEFT),
            (ButtonMask.R1, ds4.DS4_BUTTON_SHOULDER_RIGHT),
            (ButtonMask.L3, ds4.DS4_BUTTON_THUMB_LEFT),
            (ButtonMask.R3, ds4.DS4_BUTTON_THUMB_RIGHT),
            (ButtonMask.CREATE, ds4.DS4_BUTTON_SHARE),
            (ButtonMask.OPTIONS, ds4.DS4_BUTTON_OPTIONS),
        )

        buttons = frame.buttons
        for mask, dbtn in mapping:
            if buttons & mask:
                pad.press_button(button=dbtn)
            else:
                pad.release_button(button=dbtn)

        # Special PS / Touchpad buttons
        if buttons & ButtonMask.PS:
            pad.press_special_button(special_button=vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_PS)
        else:
            pad.release_special_button(special_button=vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_PS)

        if buttons & ButtonMask.TOUCHPAD_CLICK:
            pad.press_special_button(special_button=vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_TOUCHPAD)
        else:
            pad.release_special_button(special_button=vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_TOUCHPAD)

        # 8-way D-pad hat
        up = bool(buttons & ButtonMask.DPAD_UP)
        down = bool(buttons & ButtonMask.DPAD_DOWN)
        left = bool(buttons & ButtonMask.DPAD_LEFT)
        right = bool(buttons & ButtonMask.DPAD_RIGHT)

        if up and right:
            hat = dpad_enum.DS4_BUTTON_DPAD_NORTHEAST
        elif up and left:
            hat = dpad_enum.DS4_BUTTON_DPAD_NORTHWEST
        elif down and right:
            hat = dpad_enum.DS4_BUTTON_DPAD_SOUTHEAST
        elif down and left:
            hat = dpad_enum.DS4_BUTTON_DPAD_SOUTHWEST
        elif up:
            hat = dpad_enum.DS4_BUTTON_DPAD_NORTH
        elif down:
            hat = dpad_enum.DS4_BUTTON_DPAD_SOUTH
        elif left:
            hat = dpad_enum.DS4_BUTTON_DPAD_WEST
        elif right:
            hat = dpad_enum.DS4_BUTTON_DPAD_EAST
        else:
            hat = dpad_enum.DS4_BUTTON_DPAD_NONE
        pad.directional_pad(direction=hat)

        l2 = frame.l2 if frame.l2 > 0 else (255 if (buttons & ButtonMask.L2_DIGITAL) else 0)
        r2 = frame.r2 if frame.r2 > 0 else (255 if (buttons & ButtonMask.R2_DIGITAL) else 0)
        pad.left_trigger(value=l2)
        pad.right_trigger(value=r2)

        pad.left_joystick(x_value=frame.lx, y_value=frame.ly)
        pad.right_joystick(x_value=frame.rx, y_value=frame.ry)

    def reset(self) -> None:
        if self._pad is not None:
            self._pad.reset()
            self._pad.update()

    def close(self) -> None:
        if self._pad is not None:
            try:
                self._pad.reset()
                self._pad.update()
            except Exception:
                pass
            self._pad = None
        self._on_rumble = None


def create_gamepad_backend(mode: GamepadMode, mock: bool = False) -> GamepadBackend:
    if mock:
        return MockGamepadBackend(mode=mode)
    return ViGEmGamepadBackend(mode=mode)
