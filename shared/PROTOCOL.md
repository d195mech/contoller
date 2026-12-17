# PS5 iPhone Controller — Binary Wire Protocol (v1)

This protocol is designed for **ultra-low-latency (<2 ms over USB, <5 ms over Wi-Fi/BLE)** bidirectional streaming between the iPhone DualSense UI app and the Windows PC Virtual Controller Bridge.

All multi-byte integers are **Little-Endian**.
All packets are compact fixed-size binary frames so they fit inside a single BLE GATT notification/write packet (<= 28 bytes) as well as TCP (USB `usbmuxd`) and UDP (Wi-Fi) frames.

---

## 1. Frame Header (Common)

| Offset | Size | Field | Description |
|---|---|---|---|
| 0 | 2 | `magic` | `0x50 0x35` (`"P5"`) |
| 2 | 1 | `version` | `0x01` |
| 3 | 1 | `msg_type` | `0x01` = Controller Input (iPhone -> PC)<br>`0x02` = Game Haptics (PC -> iPhone)<br>`0x03` = Handshake / Heartbeat (Bidirectional) |

---

## 2. `0x01` Controller Input Frame (iPhone -> PC) — 24 Bytes

| Offset | Size | Type | Field | Description |
|---|---|---|---|---|
| 0 | 4 | Header | `magic, ver, type` | `50 35 01 01` |
| 4 | 4 | `uint32` | `seq` | Monotonic packet sequence number |
| 8 | 4 | `uint32` | `buttons` | Bitmask of digital buttons (see table below) |
| 12 | 2 | `int16` | `lx` | Left Stick X (`-32768` left .. `32767` right) |
| 14 | 2 | `int16` | `ly` | Left Stick Y (`-32768` down .. `32767` up) |
| 16 | 2 | `int16` | `rx` | Right Stick X (`-32768` left .. `32767` right) |
| 18 | 2 | `int16` | `ry` | Right Stick Y (`-32768` down .. `32767` up) |
| 20 | 1 | `uint8` | `l2` | Left Trigger analog (`0..255`) |
| 21 | 1 | `uint8` | `r2` | Right Trigger analog (`0..255`) |
| 22 | 1 | `uint8` | `touch_x` | Touchpad X (`0..255`, `0` when untouched) |
| 23 | 1 | `uint8` | `touch_y` | Touchpad Y (`0..255`, `0` when untouched) |

### Button Bitmask (`buttons`, `uint32`)

| Bit | Mask | PS5 DualSense | Xbox 360 Equivalent |
|---|---|---|---|
| 0 | `0x0001` | Cross (`✕`) | A |
| 1 | `0x0002` | Circle (`○`) | B |
| 2 | `0x0004` | Square (`□`) | X |
| 3 | `0x0008` | Triangle (`△`) | Y |
| 4 | `0x0010` | D-Pad Up | D-Pad Up |
| 5 | `0x0020` | D-Pad Down | D-Pad Down |
| 6 | `0x0040` | D-Pad Left | D-Pad Left |
| 7 | `0x0080` | D-Pad Right | D-Pad Right |
| 8 | `0x0100` | L1 | LB |
| 9 | `0x0200` | R1 | RB |
| 10 | `0x0400` | L3 (Left Stick Click) | LS |
| 11 | `0x0800` | R3 (Right Stick Click) | RS |
| 12 | `0x1000` | Create (Share) | Back / View |
| 13 | `0x2000` | Options | Start / Menu |
| 14 | `0x4000` | PS Button | Guide |
| 15 | `0x8000` | Touchpad Click | (Virtual / Back) |
| 16 | `0x10000` | L2 Digital | LT > threshold |
| 17 | `0x20000` | R2 Digital | RT > threshold |
| 18 | `0x40000` | Touchpad Active | — |

---

## 3. `0x02` Game Haptics Frame (PC -> iPhone) — 16 Bytes

Sent whenever the PC game updates force feedback / vibration (XInput `XINPUT_VIBRATION` or DualShock 4 / DualSense HID rumble report) or at a periodic keepalive rate while active.

| Offset | Size | Type | Field | Description |
|---|---|---|---|---|
| 0 | 4 | Header | `magic, ver, type` | `50 35 01 02` |
| 4 | 4 | `uint32` | `seq` | Monotonic haptic sequence number |
| 8 | 1 | `uint8` | `large_motor` | Low-frequency heavy rumble (`0..255`, engine/road/explosion) |
| 9 | 1 | `uint8` | `small_motor` | High-frequency sharp rumble (`0..255`, gravel/skid/impact) |
| 10 | 1 | `uint8` | `flags` | Bit 0: `game_vibration_active`<br>Bit 1: `transient_spike` (crash/gear shift)<br>Bit 2: `test_pattern_mode` |
| 11 | 1 | `uint8` | `led_r` | Lightbar Red (`0..255`) |
| 12 | 1 | `uint8` | `led_g` | Lightbar Green (`0..255`) |
| 13 | 1 | `uint8` | `led_b` | Lightbar Blue (`0..255`) |
| 14 | 2 | `uint16` | `timestamp_ms` | Wrapping millisecond timestamp for jitter/latency smoothing |

### How Game-Tuned Vibration Works on iPhone (`CoreHaptics`)
1. When the user **enables Vibration in a PC game** (e.g., Asphalt 8, Forza, GTA V), Windows routes the game's XInput/DirectInput rumble calls to our virtual ViGEmBus gamepad.
2. ViGEmBus invokes our callback with `(large_motor, small_motor)` (0–255 each).
3. The PC Bridge immediately forwards `0x02` frames to the iPhone over USB (`usbmuxd`), Bluetooth LE, or Wi-Fi.
4. The iPhone `GameHapticEngine` maps:
   - `large_motor` -> **Continuous Low-Sharpness Engine/Road Player** (`sharpness` 0.15–0.35, perceptual intensity curve)
   - `small_motor` -> **Continuous Crisp Texture/Tire Player** (`sharpness` 0.78–0.98) + **Transient Impact Events** on sharp positive deltas (`transient_spike` or delta > 45).
5. When the user **turns Vibration OFF in the PC game**, the game sends `(0, 0)` (or stops sending rumble), so the PC bridge sends `(0, 0)` and the iPhone smoothly silences both haptic players.

---

## 4. `0x03` Handshake / Heartbeat Frame — 16 Bytes

| Offset | Size | Type | Field | Description |
|---|---|---|---|---|
| 0 | 4 | Header | `magic, ver, type` | `50 35 01 03` |
| 4 | 4 | `uint32` | `timestamp_ms` | Sender timestamp (echoed back for RTT latency calculation) |
| 8 | 1 | `uint8` | `role` | `1` = iPhone Client, `2` = PC Bridge |
| 9 | 1 | `uint8` | `transport` | `1` = USB (`usbmuxd`), `2` = Bluetooth LE, `3` = Wi-Fi UDP, `4` = Web / WebSocket |
| 10 | 1 | `uint8` | `is_ack` | `0` = Ping / Hello, `1` = Pong / Ack |
| 11 | 1 | `uint8` | `gamepad_mode` | `1` = Xbox 360 (XInput), `2` = DualShock 4 |
| 12 | 4 | `uint32` | `reserved` | `0` |

---

## 5. Framing Over Stream vs Datagram Transports

- **UDP (Wi-Fi)** & **BLE GATT**: 1 packet = 1 frame (`len` = 24, 16, or 16 bytes).
- **TCP (`usbmuxd` USB Cable)**: Each frame is self-describing by `msg_type` (byte 3) with exact fixed length (`0x01` -> 24B, `0x02` -> 16B, `0x03` -> 16B), so the stream parser reads header `4 bytes`, validates `magic == "P5"`, and reads the remaining `12` or `20` bytes with zero framing ambiguity.
