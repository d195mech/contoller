"""Tkinter live desktop dashboard for the PS5 iPhone Controller Bridge."""

from __future__ import annotations

import asyncio
import threading
import tkinter as tk
from tkinter import ttk
from typing import Optional

from .bridge_server import BridgeSnapshot, ControllerBridgeServer
from .protocol import GamepadMode, TransportType


class BridgeDashboardApp:
    """Clean dark-mode desktop dashboard showing link status, inputs, and live game rumble."""

    def __init__(
        self,
        gamepad_mode: GamepadMode = GamepadMode.XBOX360,
        mock_gamepad: bool = False,
    ) -> None:
        self.gamepad_mode = gamepad_mode
        self.mock_gamepad = mock_gamepad

        self.root = tk.Tk()
        self.root.title("PS5 iPhone Controller — PC Bridge")
        self.root.geometry("560x470")
        self.root.configure(bg="#0D1117")
        self.root.resizable(False, False)

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server: Optional[ControllerBridgeServer] = None
        self._thread: Optional[threading.Thread] = None
        self._latest_snapshot = BridgeSnapshot(gamepad_mode=gamepad_mode)
        self._error_msg: Optional[str] = None

        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TProgressbar", troughcolor="#1C2333", background="#00A8FF", thickness=16)

        header = tk.Frame(self.root, bg="#0D1117")
        header.pack(fill="x", padx=20, pady=(16, 8))

        tk.Label(
            header,
            text="PS5 iPhone Controller Bridge",
            font=("Segoe UI", 16, "bold"),
            fg="#F0F6FC",
            bg="#0D1117",
        ).pack(anchor="w")

        tk.Label(
            header,
            text="Plug iPhone via USB, pair over Bluetooth LE, or open App on same Wi-Fi",
            font=("Segoe UI", 9),
            fg="#8B949E",
            bg="#0D1117",
        ).pack(anchor="w", pady=(2, 0))

        # Connection Card
        conn_card = tk.Frame(self.root, bg="#161B22", highlightbackground="#30363D", highlightthickness=1)
        conn_card.pack(fill="x", padx=20, pady=8)

        self.conn_badge = tk.Label(
            conn_card,
            text="● Waiting for iPhone (USB / BLE / Wi-Fi)...",
            font=("Segoe UI", 11, "bold"),
            fg="#F0883E",
            bg="#161B22",
        )
        self.conn_badge.pack(anchor="w", padx=14, pady=(10, 4))

        self.mode_label = tk.Label(
            conn_card,
            text=f"Virtual Gamepad: {self.gamepad_mode.name} {'(Mock Mode)' if self.mock_gamepad else '(ViGEmBus)'}",
            font=("Segoe UI", 9),
            fg="#8B949E",
            bg="#161B22",
        )
        self.mode_label.pack(anchor="w", padx=14, pady=(0, 2))

        self.web_url_label = tk.Label(
            conn_card,
            text="iPhone Safari URL: starting...",
            font=("Consolas", 10, "bold"),
            fg="#58A6FF",
            bg="#161B22",
        )
        self.web_url_label.pack(anchor="w", padx=14, pady=(0, 10))

        # Game Vibration Telemetry Card
        vib_card = tk.Frame(self.root, bg="#161B22", highlightbackground="#30363D", highlightthickness=1)
        vib_card.pack(fill="x", padx=20, pady=8)

        vib_top = tk.Frame(vib_card, bg="#161B22")
        vib_top.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(
            vib_top,
            text="PC Game Vibration (Forwarded to iPhone CoreHaptics)",
            font=("Segoe UI", 10, "bold"),
            fg="#F0F6FC",
            bg="#161B22",
        ).pack(side="left")

        self.vib_status = tk.Label(
            vib_top,
            text="IDLE",
            font=("Segoe UI", 9, "bold"),
            fg="#8B949E",
            bg="#161B22",
        )
        self.vib_status.pack(side="right")

        tk.Label(
            vib_card,
            text="Large Motor (Engine / Road Surface — Low Frequency)",
            font=("Segoe UI", 9),
            fg="#C9D1D9",
            bg="#161B22",
        ).pack(anchor="w", padx=14)
        self.large_bar = ttk.Progressbar(vib_card, maximum=255, length=500)
        self.large_bar.pack(padx=14, pady=(3, 8))

        tk.Label(
            vib_card,
            text="Small Motor (Asphalt Texture / Skid / Impact — Crisp High Frequency)",
            font=("Segoe UI", 9),
            fg="#C9D1D9",
            bg="#161B22",
        ).pack(anchor="w", padx=14)
        self.small_bar = ttk.Progressbar(vib_card, maximum=255, length=500)
        self.small_bar.pack(padx=14, pady=(3, 12))

        # Asphalt 8 Road Vibration Test Buttons
        test_card = tk.Frame(self.root, bg="#161B22", highlightbackground="#30363D", highlightthickness=1)
        test_card.pack(fill="x", padx=20, pady=8)

        tk.Label(
            test_card,
            text="Test Tuned Road Vibration (Asphalt 8 Surface Preview)",
            font=("Segoe UI", 10, "bold"),
            fg="#F0F6FC",
            bg="#161B22",
        ).pack(anchor="w", padx=14, pady=(10, 6))

        btn_row = tk.Frame(test_card, bg="#161B22")
        btn_row.pack(fill="x", padx=14, pady=(0, 12))

        patterns = [
            ("Smooth Road", "smooth_asphalt"),
            ("Cobblestone", "cobblestone"),
            ("Drift Skid", "drift_skid"),
            ("Nitro Boost", "nitro_boost"),
            ("Crash", "crash_impact"),
        ]
        for label, key in patterns:
            tk.Button(
                btn_row,
                text=label,
                command=lambda k=key: self._trigger_test(k),
                bg="#21262D",
                fg="#F0F6FC",
                activebackground="#30363D",
                activeforeground="#FFFFFF",
                relief="flat",
                padx=8,
                pady=5,
                font=("Segoe UI", 9),
            ).pack(side="left", padx=(0, 6))

        # Input Telemetry Footer
        self.footer_label = tk.Label(
            self.root,
            text="Packets: In 0 | Haptic 0 | Sticks: (0, 0) / (0, 0)",
            font=("Consolas", 9),
            fg="#8B949E",
            bg="#0D1117",
        )
        self.footer_label.pack(anchor="w", padx=20, pady=(6, 10))

    def _trigger_test(self, pattern_name: str) -> None:
        if self._loop is not None and self._server is not None:
            asyncio.run_coroutine_threadsafe(
                self._server.start_test_pattern(pattern_name, duration_sec=2.5),
                self._loop,
            )

    def _start_backend(self) -> None:
        async def _runner() -> None:
            server = ControllerBridgeServer(
                gamepad_mode=self.gamepad_mode,
                mock_gamepad=self.mock_gamepad,
                on_status=lambda snap: setattr(self, "_latest_snapshot", snap),
            )
            self._server = server
            try:
                await server.start()
                while True:
                    await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                await server.stop()
            except Exception as exc:
                self._error_msg = str(exc)

        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        task = loop.create_task(_runner())
        self._backend_task = task
        try:
            loop.run_forever()
        finally:
            loop.close()

    def _poll_ui(self) -> None:
        if self._error_msg:
            self.conn_badge.config(text=f"✖ {self._error_msg[:64]}", fg="#F85149")
        else:
            snap = self._latest_snapshot
            if snap.active_transport is not None:
                color = "#3FB950" if snap.active_transport == TransportType.USB else "#58A6FF"
                self.conn_badge.config(text=f"● Connected via {snap.active_label}", fg=color)
            else:
                self.conn_badge.config(text=f"● {snap.active_label}", fg="#F0883E")

            if snap.web_url:
                self.web_url_label.config(text=f"Open on iPhone Browser (Brave/Safari): {snap.web_url}")

            self.large_bar["value"] = snap.large_motor
            self.small_bar["value"] = snap.small_motor
            if snap.vibration_active:
                mode_tag = f"TEST: {snap.test_pattern}" if snap.test_pattern else "GAME ACTIVE"
                self.vib_status.config(
                    text=f"{mode_tag} ({snap.large_motor}/{snap.small_motor})",
                    fg="#3FB950",
                )
            else:
                self.vib_status.config(text="IDLE (Turn Vibration ON in Game)", fg="#8B949E")

            lx = snap.last_input.lx if snap.last_input else 0
            ly = snap.last_input.ly if snap.last_input else 0
            rx = snap.last_input.rx if snap.last_input else 0
            ry = snap.last_input.ry if snap.last_input else 0
            self.footer_label.config(
                text=f"Packets: In {snap.input_frames} | Haptic {snap.haptic_frames} | L({lx},{ly}) R({rx},{ry})"
            )

        self.root.after(40, self._poll_ui)

    def _on_close(self) -> None:
        if self._loop is not None and hasattr(self, "_backend_task"):
            self._loop.call_soon_threadsafe(self._backend_task.cancel)
            self._loop.call_soon_threadsafe(self._loop.stop)
        self.root.destroy()

    def run(self) -> None:
        self._thread = threading.Thread(target=self._start_backend, daemon=True)
        self._thread.start()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(50, self._poll_ui)
        self.root.mainloop()
