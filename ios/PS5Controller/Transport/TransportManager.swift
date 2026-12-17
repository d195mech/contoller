import Combine
import Foundation
import SwiftUI

/// Coordinates USB (`usbmuxd`), Bluetooth LE, and Wi-Fi Bonjour seamlessly.
/// Automatically prefers the lowest-latency active link: USB > Bluetooth LE > Wi-Fi.
final class TransportManager: ObservableObject {
    @Published private(set) var activeTransport: TransportKind?
    @Published private(set) var connectionStatusText: String = "Searching for PC Bridge..."
    @Published private(set) var latencyMs: Int?
    @Published var manualPCAddress: String = ""

    private let usb = USBServerTransport()
    private let ble = BLEPeripheralTransport()
    private let wifi = WiFiDiscoveryTransport()

    private let controllerState: ControllerState
    private let hapticEngine: GameHapticEngine

    private var connectedKinds: Set<TransportKind> = []
    private var wifiLabel: String = "Wi-Fi Auto"
    private var sendTimer: DispatchSourceTimer?
    private var keepaliveTick: UInt32 = 0
    private var inputSeq: UInt32 = 0
    private var lastEncodedInput: Data?
    private var lastPingTimestampMs: UInt32 = 0
    private var cancellables: Set<AnyCancellable> = []

    init(controllerState: ControllerState, hapticEngine: GameHapticEngine) {
        self.controllerState = controllerState
        self.hapticEngine = hapticEngine
        wireCallbacks()
    }

    func start() {
        hapticEngine.prepare()
        usb.start()
        ble.start()
        wifi.start()
        startStreamingLoop()
    }

    func stop() {
        sendTimer?.cancel()
        sendTimer = nil
        hapticEngine.stopAll()
        usb.stop()
        ble.stop()
        wifi.stop()
    }

    func applyManualWiFiHost() {
        wifi.connectManually(host: manualPCAddress)
    }

    private func wireCallbacks() {
        usb.onConnected = { [weak self] in self?.markConnected(.usb, detail: "USB Cable (<2ms)") }
        usb.onDisconnected = { [weak self] in self?.markDisconnected(.usb) }
        usb.onFrame = { [weak self] frame in self?.handleIncomingFrame(frame, from: .usb) }

        ble.onConnected = { [weak self] in self?.markConnected(.bluetooth, detail: "Bluetooth LE") }
        ble.onDisconnected = { [weak self] in self?.markDisconnected(.bluetooth) }
        ble.onFrame = { [weak self] frame in self?.handleIncomingFrame(frame, from: .bluetooth) }

        wifi.onConnected = { [weak self] label in
            self?.wifiLabel = "Wi-Fi (\(label))"
            self?.markConnected(.wifi, detail: "Wi-Fi Auto")
        }
        wifi.onDisconnected = { [weak self] in self?.markDisconnected(.wifi) }
        wifi.onFrame = { [weak self] frame in self?.handleIncomingFrame(frame, from: .wifi) }
    }

    private func markConnected(_ kind: TransportKind, detail: String) {
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            self.connectedKinds.insert(kind)
            self.updateBestTransport()
            self.sendHandshake(on: kind)
        }
    }

    private func markDisconnected(_ kind: TransportKind) {
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            self.connectedKinds.remove(kind)
            self.updateBestTransport()
            if self.activeTransport == nil {
                self.hapticEngine.stopAll()
                self.controllerState.gameVibrationActive = false
                self.controllerState.gameLargeMotor = 0
                self.controllerState.gameSmallMotor = 0
                self.latencyMs = nil
            }
        }
    }

    private func updateBestTransport() {
        let best: TransportKind?
        if connectedKinds.contains(.usb) {
            best = .usb
        } else if connectedKinds.contains(.bluetooth) {
            best = .bluetooth
        } else if connectedKinds.contains(.wifi) {
            best = .wifi
        } else {
            best = nil
        }

        activeTransport = best
        switch best {
        case .usb:
            connectionStatusText = "USB Cable Connected"
        case .bluetooth:
            connectionStatusText = "Bluetooth LE Connected"
        case .wifi:
            connectionStatusText = wifiLabel
        case nil:
            connectionStatusText = "Searching for PC Bridge..."
        }
    }

    private func handleIncomingFrame(_ frame: DecodedWireFrame, from source: TransportKind) {
        switch frame {
        case .haptic(let h):
            hapticEngine.applyGameHaptics(
                frame: h,
                enabled: controllerState.gameHapticsEnabled,
                gain: controllerState.hapticGain
            )
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.controllerState.gameLargeMotor = Double(h.largeMotor) / 255.0
                self.controllerState.gameSmallMotor = Double(h.smallMotor) / 255.0
                self.controllerState.gameVibrationActive = (h.largeMotor > 0 || h.smallMotor > 0) && self.controllerState.gameHapticsEnabled
                self.controllerState.lightbarColor = Color(
                    red: Double(h.ledR) / 255.0,
                    green: Double(h.ledG) / 255.0,
                    blue: Double(h.ledB) / 255.0
                )
            }

        case .handshake(let hs):
            if hs.isAck == 1 {
                let nowMs = currentMillis32()
                let rtt = Int(nowMs &- hs.timestampMs)
                if rtt >= 0 && rtt < 2000 {
                    DispatchQueue.main.async { [weak self] in
                        self?.latencyMs = rtt
                    }
                }
            } else {
                // Reply with Ack
                let ack = HandshakeWireFrame(
                    timestampMs: hs.timestampMs,
                    role: 1,
                    transport: source.rawValue,
                    isAck: 1,
                    gamepadMode: hs.gamepadMode,
                    reserved: 0
                ).encode()
                sendData(ack, on: source)
            }
        }
    }

    private func startStreamingLoop() {
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue.main)
        // 120 Hz polling for zero-lag stick & trigger responsiveness
        timer.schedule(deadline: .now(), repeating: .milliseconds(8))
        timer.setEventHandler { [weak self] in
            self?.tickInputStream()
        }
        timer.resume()
        sendTimer = timer
    }

    private func tickInputStream() {
        guard let active = activeTransport else { return }
        keepaliveTick &+= 1

        let nextSeq = inputSeq &+ 1
        let frame = controllerState.toWireFrame(seq: nextSeq)
        let data = frame.encode()

        // Compare payload bytes (excluding seq bytes 4..7) so idle stays quiet except 25 Hz keepalive
        let payloadChanged = lastEncodedInput == nil || lastEncodedInput!.dropFirst(8) != data.dropFirst(8)
        let isKeepalive = (keepaliveTick % 5) == 0

        if payloadChanged || isKeepalive {
            inputSeq = nextSeq
            lastEncodedInput = data
            sendData(data, on: active)
        }

        // Send RTT ping every ~1 second
        if (keepaliveTick % 120) == 0 {
            sendHandshake(on: active)
        }
    }

    private func sendHandshake(on kind: TransportKind) {
        let nowMs = currentMillis32()
        lastPingTimestampMs = nowMs
        let hello = HandshakeWireFrame(
            timestampMs: nowMs,
            role: 1,
            transport: kind.rawValue,
            isAck: 0,
            gamepadMode: 1,
            reserved: 0
        ).encode()
        sendData(hello, on: kind)
    }

    private func sendData(_ data: Data, on kind: TransportKind) {
        switch kind {
        case .usb:
            usb.send(data)
        case .bluetooth:
            ble.send(data)
        case .wifi:
            wifi.send(data)
        }
    }

    private func currentMillis32() -> UInt32 {
        UInt32(truncatingIfNeeded: Int(Date().timeIntervalSince1970 * 1000.0))
    }
}
