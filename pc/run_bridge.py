"""Entry point for the Windows PC PS5 iPhone Controller Bridge."""

from __future__ import annotations

import argparse
import asyncio
import logging

from controller_bridge.bridge_server import ControllerBridgeServer
from controller_bridge.protocol import GamepadMode


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PS5 iPhone Controller — Windows PC Bridge")
    parser.add_argument(
        "--mode",
        choices=("xbox360", "ds4"),
        default="xbox360",
        help="Virtual controller type presented to PC games (xbox360 is universally supported by Asphalt 8 / Game Pass / Steam).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run in terminal/headless mode without opening the Tkinter dashboard.",
    )
    parser.add_argument(
        "--mock-gamepad",
        action="store_true",
        help="Use an in-memory mock gamepad instead of ViGEmBus (useful for testing without driver).",
    )
    parser.add_argument("--no-usb", action="store_true", help="Disable usbmuxd USB cable transport.")
    parser.add_argument("--no-ble", action="store_true", help="Disable Bluetooth LE transport.")
    parser.add_argument("--no-wifi", action="store_true", help="Disable Wi-Fi UDP + mDNS transport.")
    parser.add_argument("--no-web", action="store_true", help="Disable HTTP + WebSocket iPhone web controller.")
    parser.add_argument("--web-port", type=int, default=8080, help="HTTP/WebSocket port for the iPhone web controller (default 8080).")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    return parser.parse_args()


async def run_headless(args: argparse.Namespace, gp_mode: GamepadMode) -> None:
    server = ControllerBridgeServer(
        gamepad_mode=gp_mode,
        mock_gamepad=args.mock_gamepad,
        enable_usb=not args.no_usb,
        enable_ble=not args.no_ble,
        enable_wifi=not args.no_wifi,
        enable_web=not args.no_web,
        web_port=args.web_port,
    )
    await server.start()
    print("PS5 iPhone Controller Bridge running (Ctrl+C to quit).")
    print(f"Virtual Gamepad Mode: {gp_mode.name} | Transports: USB={not args.no_usb}, BLE={not args.no_ble}, Wi-Fi={not args.no_wifi}, Web={not args.no_web}")
    if server.web_transport is not None:
        from controller_bridge.web_transport import get_lan_ips
        for ip in get_lan_ips():
            print(f"  -> Open on iPhone (Brave / Safari): http://{ip}:{server.web_transport.bound_port}")
    try:
        while True:
            await asyncio.sleep(1.0)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await server.stop()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    gp_mode = GamepadMode.DUALSHOCK4 if args.mode == "ds4" else GamepadMode.XBOX360

    if args.headless:
        try:
            asyncio.run(run_headless(args, gp_mode))
        except KeyboardInterrupt:
            pass
    else:
        from controller_bridge.dashboard_ui import BridgeDashboardApp

        app = BridgeDashboardApp(gamepad_mode=gp_mode, mock_gamepad=args.mock_gamepad)
        app.run()


if __name__ == "__main__":
    main()
