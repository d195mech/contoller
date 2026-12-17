"""Unified multi-transport PC bridge server orchestrating USB, BLE, Wi-Fi, and ViGEmBus."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Callable, Optional

from .ble_transport import BLECentralTransport
from .haptic_processor import HapticProcessor, sample_asphalt_road_pattern
from .protocol import (
    DEFAULT_UDP_PORT,
    DEFAULT_USB_TCP_PORT,
    DecodedFrame,
    GamepadMode,
    HandshakeFrame,
    HapticFrame,
    InputFrame,
    TransportType,
)
from .usb_transport import USBUsbmuxTransport
from .virtual_gamepad import GamepadBackend, create_gamepad_backend
from .web_transport import DEFAULT_WEB_PORT, WebControllerTransport
from .wifi_transport import WiFiUDPTransport

logger = logging.getLogger(__name__)

# Lower number = higher priority
_TRANSPORT_PRIORITY = {
    TransportType.USB: 0,
    TransportType.BLUETOOTH: 1,
    TransportType.WIFI: 2,
    TransportType.WEB: 3,
}


@dataclass(slots=True)
class BridgeSnapshot:
    active_transport: Optional[TransportType] = None
    active_label: str = "Waiting for iPhone..."
    web_url: str = ""
    gamepad_mode: GamepadMode = GamepadMode.XBOX360
    large_motor: int = 0
    small_motor: int = 0
    vibration_active: bool = False
    input_frames: int = 0
    haptic_frames: int = 0
    last_input: Optional[InputFrame] = None
    test_pattern: Optional[str] = None


class ControllerBridgeServer:
    """Runs USB, BLE, and Wi-Fi transports simultaneously and bridges to Virtual Gamepad."""

    def __init__(
        self,
        gamepad_mode: GamepadMode = GamepadMode.XBOX360,
        mock_gamepad: bool = False,
        enable_usb: bool = True,
        enable_ble: bool = True,
        enable_wifi: bool = True,
        enable_web: bool = True,
        udp_port: int = DEFAULT_UDP_PORT,
        usb_port: int = DEFAULT_USB_TCP_PORT,
        web_port: int = DEFAULT_WEB_PORT,
        enable_mdns: bool = True,
        on_status: Optional[Callable[[BridgeSnapshot], None]] = None,
    ) -> None:
        self.gamepad_mode = gamepad_mode
        self.gamepad: GamepadBackend = create_gamepad_backend(gamepad_mode, mock=mock_gamepad)
        self.haptics = HapticProcessor()
        self._on_status = on_status

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._connected_labels: dict[TransportType, str] = {}
        self._active_transport: Optional[TransportType] = None
        self._input_count: int = 0
        self._last_input: Optional[InputFrame] = None
        self._running: bool = False
        self._watchdog_task: Optional[asyncio.Task] = None
        self._test_task: Optional[asyncio.Task] = None
        self._active_test_pattern: Optional[str] = None

        self.usb_transport = (
            USBUsbmuxTransport(
                on_frame=self._handle_frame,
                on_connected=self._handle_connected,
                on_disconnected=self._handle_disconnected,
                target_port=usb_port,
                gamepad_mode=gamepad_mode,
            )
            if enable_usb
            else None
        )
        self.ble_transport = (
            BLECentralTransport(
                on_frame=self._handle_frame,
                on_connected=self._handle_connected,
                on_disconnected=self._handle_disconnected,
                gamepad_mode=gamepad_mode,
            )
            if enable_ble
            else None
        )
        self.wifi_transport = (
            WiFiUDPTransport(
                on_frame=self._handle_frame,
                on_connected=self._handle_connected,
                on_disconnected=self._handle_disconnected,
                port=udp_port,
                gamepad_mode=gamepad_mode,
                enable_mdns=enable_mdns,
            )
            if enable_wifi
            else None
        )
        self.web_transport = (
            WebControllerTransport(
                on_frame=self._handle_frame,
                on_connected=self._handle_connected,
                on_disconnected=self._handle_disconnected,
                port=web_port,
                gamepad_mode=gamepad_mode,
            )
            if enable_web
            else None
        )

    @property
    def active_transport(self) -> Optional[TransportType]:
        return self._active_transport

    def snapshot(self) -> BridgeSnapshot:
        label = (
            self._connected_labels.get(self._active_transport, "Connected")
            if self._active_transport is not None
            else "Waiting for iPhone (Open Web URL / USB / BLE)..."
        )
        web_url = self.web_transport.primary_url() if self.web_transport is not None else ""
        return BridgeSnapshot(
            active_transport=self._active_transport,
            active_label=label,
            web_url=web_url,
            gamepad_mode=self.gamepad_mode,
            large_motor=self.haptics.telemetry.large_motor,
            small_motor=self.haptics.telemetry.small_motor,
            vibration_active=self.haptics.telemetry.active,
            input_frames=self._input_count,
            haptic_frames=self.haptics.telemetry.frames_sent,
            last_input=self._last_input,
            test_pattern=self._active_test_pattern,
        )

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._running = True
        self.gamepad.start(self._on_gamepad_rumble_threadsafe)

        if self.wifi_transport is not None:
            await self.wifi_transport.start()
        if self.web_transport is not None:
            await self.web_transport.start()
        if self.usb_transport is not None:
            await self.usb_transport.start()
        if self.ble_transport is not None:
            await self.ble_transport.start()

        self._watchdog_task = asyncio.create_task(self._haptic_watchdog_loop(), name="haptic-watchdog")
        self._emit_status()

    async def stop(self) -> None:
        self._running = False
        await self.stop_test_pattern()

        if self._watchdog_task is not None:
            self._watchdog_task.cancel()
            try:
                await self._watchdog_task
            except asyncio.CancelledError:
                pass
            self._watchdog_task = None

        # Silence phone haptics on shutdown
        zero_frame = self.haptics.process_game_rumble(0, 0)
        if zero_frame is not None:
            await self._send_to_active(zero_frame.encode())

        for transport in (self.usb_transport, self.ble_transport, self.wifi_transport, self.web_transport):
            if transport is not None:
                await transport.stop()

        self.gamepad.close()

    def _select_best_transport(self) -> Optional[TransportType]:
        if not self._connected_labels:
            return None
        return min(self._connected_labels.keys(), key=lambda t: _TRANSPORT_PRIORITY.get(t, 99))

    def _handle_connected(self, transport: TransportType, label: str) -> None:
        self._connected_labels[transport] = label
        self._active_transport = self._select_best_transport()
        logger.info("Transport connected: %s (active=%s)", label, self._active_transport)
        self._emit_status()

    def _handle_disconnected(self, transport: TransportType) -> None:
        if transport in self._connected_labels:
            self._connected_labels.pop(transport, None)
            self._active_transport = self._select_best_transport()
            if self._active_transport is None:
                self.gamepad.reset()
            logger.info("Transport disconnected: %s (active=%s)", transport.name, self._active_transport)
            self._emit_status()

    def _handle_frame(self, frame: DecodedFrame, source: TransportType) -> None:
        # Prefer highest-priority connected transport for input so Wi-Fi jitter doesn't fight USB
        if self._active_transport is not None and source != self._active_transport:
            if _TRANSPORT_PRIORITY.get(source, 99) > _TRANSPORT_PRIORITY.get(self._active_transport, 99):
                return

        if isinstance(frame, InputFrame):
            self._input_count += 1
            self._last_input = frame
            self.gamepad.apply_input(frame)
            if self._input_count % 15 == 0:
                self._emit_status()
        elif isinstance(frame, HandshakeFrame):
            if frame.is_ack == 0 and source in (TransportType.USB, TransportType.BLUETOOTH):
                ack = HandshakeFrame(
                    timestamp_ms=frame.timestamp_ms,
                    role=2,
                    transport=int(source),
                    is_ack=1,
                    gamepad_mode=int(self.gamepad_mode),
                ).encode()
                asyncio.create_task(self._send_to_transport(source, ack))

    def _on_gamepad_rumble_threadsafe(self, large_motor: int, small_motor: int, led_number: int) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(self._process_and_send_rumble, large_motor, small_motor, None, False)

    def _process_and_send_rumble(
        self,
        large_motor: int,
        small_motor: int,
        led_rgb: Optional[tuple[int, int, int]],
        test_mode: bool,
    ) -> None:
        frame = self.haptics.process_game_rumble(
            large_motor=large_motor,
            small_motor=small_motor,
            led_rgb=led_rgb,
            test_mode=test_mode,
        )
        if frame is not None:
            asyncio.create_task(self._send_to_active(frame.encode()))
            self._emit_status()

    async def _send_to_transport(self, transport: TransportType, data: bytes) -> bool:
        if transport == TransportType.USB and self.usb_transport is not None:
            return await self.usb_transport.send(data)
        if transport == TransportType.BLUETOOTH and self.ble_transport is not None:
            return await self.ble_transport.send(data)
        if transport == TransportType.WIFI and self.wifi_transport is not None:
            return await self.wifi_transport.send(data)
        if transport == TransportType.WEB and self.web_transport is not None:
            return await self.web_transport.send(data)
        return False

    async def _send_to_active(self, data: bytes) -> bool:
        if self._active_transport is None:
            return False
        return await self._send_to_transport(self._active_transport, data)

    async def _haptic_watchdog_loop(self) -> None:
        while self._running:
            await asyncio.sleep(0.4)
            if self._active_test_pattern is not None:
                continue
            frame = self.haptics.check_watchdog()
            if frame is not None:
                await self._send_to_active(frame.encode())
                self._emit_status()

    async def start_test_pattern(self, pattern_name: str, duration_sec: float = 2.5) -> None:
        await self.stop_test_pattern()
        self._active_test_pattern = pattern_name
        self._emit_status()

        async def _run_pattern() -> None:
            start = time.monotonic()
            try:
                while self._running and (time.monotonic() - start) < duration_sec:
                    elapsed = time.monotonic() - start
                    large, small, rgb = sample_asphalt_road_pattern(pattern_name, elapsed)
                    self._process_and_send_rumble(large, small, rgb, test_mode=True)
                    await asyncio.sleep(1.0 / 60.0)
            finally:
                self._active_test_pattern = None
                self._process_and_send_rumble(0, 0, (0, 112, 255), test_mode=False)
                self._emit_status()

        self._test_task = asyncio.create_task(_run_pattern(), name=f"test-pattern-{pattern_name}")

    async def stop_test_pattern(self) -> None:
        if self._test_task is not None:
            self._test_task.cancel()
            try:
                await self._test_task
            except asyncio.CancelledError:
                pass
            self._test_task = None
        self._active_test_pattern = None

    def _emit_status(self) -> None:
        if self._on_status is not None:
            try:
                self._on_status(self.snapshot())
            except Exception:
                pass
