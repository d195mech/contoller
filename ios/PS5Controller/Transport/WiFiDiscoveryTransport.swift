import Foundation
import Network

/// Seamless Wi-Fi / USB-Hotspot UDP transport using Apple Bonjour (`_ps5ctrl._udp`)
/// auto-discovery, with optional manual host override.
final class WiFiDiscoveryTransport {
    var onConnected: ((String) -> Void)?
    var onDisconnected: (() -> Void)?
    var onFrame: ((DecodedWireFrame) -> Void)?

    private let queue = DispatchQueue(label: "com.ps5controller.wifi", qos: .userInteractive)
    private var browser: NWBrowser?
    private var connection: NWConnection?
    private var manualHost: String?

    private(set) var isConnected = false
    private(set) var endpointLabel: String = ""

    func start() {
        startBrowsing()
    }

    func stop() {
        browser?.cancel()
        browser = nil
        connection?.cancel()
        connection = nil
        if isConnected {
            isConnected = false
            onDisconnected?()
        }
    }

    func connectManually(host: String, port: UInt16 = ProtocolConstants.udpPort) {
        let trimmed = host.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            manualHost = nil
            startBrowsing()
            return
        }
        manualHost = trimmed
        let endpoint = NWEndpoint.hostPort(
            host: NWEndpoint.Host(trimmed),
            port: NWEndpoint.Port(rawValue: port) ?? 51788
        )
        openConnection(to: endpoint, label: "\(trimmed):\(port)")
    }

    func send(_ data: Data) {
        guard let connection, isConnected else { return }
        connection.send(content: data, completion: .contentProcessed { _ in })
    }

    private func startBrowsing() {
        guard browser == nil else { return }
        let descriptor = NWBrowser.Descriptor.bonjour(type: ProtocolConstants.bonjourServiceType, domain: "local.")
        let params = NWParameters.udp
        let browser = NWBrowser(for: descriptor, using: params)

        browser.browseResultsChangedHandler = { [weak self] results, _ in
            guard let self, self.manualHost == nil else { return }
            if let first = results.first, self.connection == nil {
                self.openConnection(to: first.endpoint, label: first.endpoint.debugDescription)
            }
        }
        browser.start(queue: queue)
        self.browser = browser
    }

    private func openConnection(to endpoint: NWEndpoint, label: String) {
        connection?.cancel()
        let conn = NWConnection(to: endpoint, using: .udp)
        connection = conn
        endpointLabel = label

        conn.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                self.isConnected = true
                self.onConnected?(label)
                self.receiveLoop(on: conn)
            case .failed, .cancelled:
                if self.connection === conn {
                    self.connection = nil
                    if self.isConnected {
                        self.isConnected = false
                        self.onDisconnected?()
                    }
                }
            default:
                break
            }
        }
        conn.start(queue: queue)
    }

    private func receiveLoop(on conn: NWConnection) {
        conn.receiveMessage { [weak self] data, _, _, error in
            guard let self else { return }
            if let data, !data.isEmpty {
                if let haptic = HapticWireFrame.decode(from: data) {
                    self.onFrame?(.haptic(haptic))
                } else if let hello = HandshakeWireFrame.decode(from: data) {
                    self.onFrame?(.handshake(hello))
                }
            }
            if error == nil && self.connection === conn {
                self.receiveLoop(on: conn)
            }
        }
    }
}
