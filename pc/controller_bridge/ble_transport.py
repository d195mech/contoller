"""
Bluetooth Low Energy (BLE) Central transport using `bleak` (Windows WinRT BLE).

Discovers the iPhone DualSense Bridge GATT service automatically, subscribes to
controller input notifications, and writes game rumble frames without response.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

from .protocol import (
    DecodedFrame,
    GamepadMode,
    HandshakeFrame,
    TransportType,
    decode_frame,
)

logger = logging.getLogger(__name__)

BLE_SERVICE_UUID = "DS5B0001-5A5A-4E6D-B001-000000000001".lower()
BLE_INPUT_CHAR_UUID = "DS5B0002-5A5A-4E6D-B001-000000000001".lower()
BLE_HAPTIC_CHAR_UUID = "DS5B0003-5A5A-4E6D-B001-000000000001".lower()


class BLECentralTransport:
    """Auto-connects to an iPhone running PS5Controller over Bluetooth LE."""

    def __init__(
        self,
        on_frame: Callable[[DecodedFrame, TransportType], None],
        on_connected: Callable[[TransportType, str], None],
        on_disconnected: Callable[[TransportType], None],
        gamepad_mode: GamepadMode = GamepadMode.XBOX360,
    ) -> None:
        self._on_frame = on_frame
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected
        self._gamepad_mode = gamepad_mode

        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._client = None
        self._send_lock = asyncio.Lock()

    @property
    def is_connected(self) -> bool:
        return self._client is not None and bool(getattr(self._client, "is_connected", False))

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._ble_loop(), name="ble-central-loop")

    async def stop(self) -> None:
        self._running = False
        await self._disconnect()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def send(self, data: bytes) -> bool:
        client = self._client
        if client is None or not client.is_connected:
            return False
        async with self._send_lock:
            try:
                await client.write_gatt_char(BLE_HAPTIC_CHAR_UUID, data, response=False)
                return True
            except Exception as exc:
                logger.debug("BLE write error: %s", exc)
                return False

    async def _disconnect(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass
            self._on_disconnected(TransportType.BLUETOOTH)

    async def _ble_loop(self) -> None:
        try:
            from bleak import BleakClient, BleakScanner  # type: ignore
        except ImportError:
            logger.info("Python package 'bleak' not installed; Bluetooth LE transport disabled.")
            return

        while self._running:
            try:
                device = await BleakScanner.find_device_by_filter(
                    lambda d, adv: (
                        BLE_SERVICE_UUID in [u.lower() for u in (adv.service_uuids or [])]
                        or (d.name and "PS5" in d.name and "Controller" in d.name)
                    ),
                    timeout=4.0,
                )
                if device is None:
                    await asyncio.sleep(1.5)
                    continue

                disconnected_event = asyncio.Event()

                def _on_ble_disconnect(_client):
                    disconnected_event.set()

                async with BleakClient(device, disconnected_callback=_on_ble_disconnect) as client:
                    self._client = client
                    label = f"Bluetooth LE ({device.name or device.address})"
                    self._on_connected(TransportType.BLUETOOTH, label)
                    logger.info("Connected to iPhone over BLE: %s", label)

                    def _on_notify(_sender, data: bytearray):
                        frame = decode_frame(bytes(data))
                        if frame is not None:
                            self._on_frame(frame, TransportType.BLUETOOTH)

                    await client.start_notify(BLE_INPUT_CHAR_UUID, _on_notify)
                    await self.send(
                        HandshakeFrame(
                            timestamp_ms=0,
                            role=2,
                            transport=TransportType.BLUETOOTH,
                            is_ack=0,
                            gamepad_mode=int(self._gamepad_mode),
                        ).encode()
                    )

                    while self._running and client.is_connected and not disconnected_event.is_set():
                        await asyncio.sleep(0.5)

                await self._disconnect()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("BLE scan/connect cycle error: %s", exc)
                await self._disconnect()
                await asyncio.sleep(2.0)
