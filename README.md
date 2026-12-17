# PS5 iPhone Controller for PC (Web PWA + Native iOS + Windows Bridge)

Turn your iPhone into a **PS5 DualSense-style on-screen controller** for Windows PC games — **no Mac required** using the built-in **Web Controller (Safari / PWA)**, or optionally build the native iOS app in the cloud for hardware CoreHaptics Taptic Engine vibration.

---

## Option A: iPhone Web Controller — Brave / Safari (No Mac Needed!)

1. **Install ViGEmBus driver** on Windows: [nefarius/ViGEmBus releases](https://github.com/nefarius/ViGEmBus/releases) (required so PC games detect a real Xbox 360 / DualShock 4 controller and send vibration).
2. **Install Python packages & start the PC Bridge**:
   ```powershell
   cd pc
   pip install -r requirements.txt
   python run_bridge.py
   ```
3. **Open the URL shown in the PC Bridge** (e.g. `http://192.168.1.50:8080`) in **Brave** (or Safari) on your iPhone:
   - **Local Network Permission**: When iOS prompts *"Allow Brave to find and connect to devices on your local network?"*, tap **Allow**.
   - **Wi-Fi**: Keep iPhone and Windows PC on the same Wi-Fi.
   - **USB Cable (<2 ms, no Wi-Fi needed)**: Plug your iPhone into the PC with USB, enable **Personal Hotspot** on iPhone (USB only), and open the PC IP shown on the bridge.
   - *(Optional full-screen PWA)*: Opening the same URL in Safari lets you tap **Share -> Add to Home Screen** to hide browser bars completely.

### Important Note About iPhone Web Vibration (Brave & Safari)
- On iOS, **every browser (Brave, Safari, Chrome, Edge)** uses Apple's WebKit engine, which **blocks `navigator.vibrate()`** for all web pages.
- To still give you **game-tuned road & impact feedback** strictly controlled by your PC game (e.g., Asphalt 8 Vibration ON/OFF):
  - **WebAudio Sub-Bass Road Rumble (`🔊` button)**: Generates low-frequency engine/asphalt hum (`large_motor`), gravel/tire-skid noise (`small_motor`), and impact thumps through the iPhone speaker/chassis *only* when the PC game sends non-zero vibration.
  - **Live Dual-Motor Telemetry & DualSense Lightbar**: Pulses visually in sync with the game's motors.
  - **Android / supporting browsers**: Automatically triggers `navigator.vibrate()` hardware vibration.

---

## Option B: Real iPhone Taptic Engine (`CoreHaptics`) Without Owning a Mac

If you want genuine hardware Taptic Engine road textures (Asphalt 8 smooth road, cobblestone, drift chatter, crash impulses) via [GameHapticEngine.swift](ios/PS5Controller/Haptics/GameHapticEngine.swift) and native `usbmuxd` / Bluetooth LE:
1. Push this repo to GitHub and run the **[Build Unsigned iOS IPA](.github/workflows/build-ios-ipa.yml)** workflow on GitHub Actions (free `macos-14` cloud runner).
2. Download `PS5Controller-unsigned.ipa` on Windows.
3. Sideload it onto your iPhone from Windows using **Sideloadly** or **AltStore** (free Apple ID).

---

## Project Layout

```
controller/
├── shared/PROTOCOL.md            # 16/24-byte low-latency binary protocol
├── web/                          # iPhone Safari PWA PS5 DualSense Controller
│   ├── index.html
│   ├── style.css
│   ├── app.js                    # Multi-touch Pointer Events + binary WebSocket + WebAudio rumble
│   ├── manifest.json
│   └── icon.svg
├── pc/                           # Windows PC Companion Bridge + Virtual Gamepad
│   ├── run_bridge.py
│   ├── controller_bridge/
│   │   ├── web_transport.py      # HTTP static server + RFC 6455 binary WebSocket (/ws)
│   │   ├── usb_transport.py      # Apple usbmuxd USB cable tunnel (for native iOS app)
│   │   ├── ble_transport.py      # Windows Bluetooth LE Central (for native iOS app)
│   │   ├── wifi_transport.py     # UDP + mDNS/Zeroconf (for native iOS app)
│   │   ├── virtual_gamepad.py    # ViGEmBus Xbox 360 / DS4 + force-feedback capture
│   │   ├── haptic_processor.py   # Spike detection, throttling, watchdog, Asphalt 8 road tests
│   │   ├── bridge_server.py      # Unified orchestrator (USB > BLE > Wi-Fi > Web)
│   │   └── dashboard_ui.py       # Tkinter desktop monitor + road vibration test buttons
│   └── tests/
├── ios/                          # Native SwiftUI + CoreHaptics iOS project
└── .github/workflows/build-ios-ipa.yml
```
