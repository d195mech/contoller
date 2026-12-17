import Foundation
import Network

/// Listens on TCP port 51789 so the Windows PC Bridge can connect directly
/// over the Lightning / USB-C cable via Apple `usbmuxd` with <2ms latency.
final class USBServerTransport {
    var onConnected: (() -> Void)?
    var onDisconnected: (() -> Void)?
    var onFrame: ((DecodedWireFrame) -> Void)?

    private let queue = DispatchQueue(label: "com.ps5controller.usb", qos: .userInteractive)
    private var listener: NWListener?
    private var connection: NWConnection?
    private let decoder = StreamWireDecoder()

    private(set) var isConnected = false

    func start() {
        guard listener == nil else { return }
        let tcpOptions = NWProtocolTCP.Options()
        tcpOptions.noDelay = true
        tcpOptions.enableKeepalive = true
        let params = NWParameters(tls: nil, tcp: tcpOptions)

        guard let port = NWEndpoint.Port(rawValue: ProtocolConstants.usbTcpPort),
              let listener = try? NWListener(using: params, on: port) else {
            return
        }

        listener.newConnectionHandler = { [weak self] newConn in
            self?.acceptConnection(newConn)
        }
        listener.stateUpdateHandler = { [weak self] state in
            if case .failed = state {
                self?.listener?.cancel()
                self?.listener = nil
            }
        }
        self.listener = listener
        listener.start(queue: queue)
    }

    func stop() {
        connection?.cancel()
        connection = nil
        listener?.cancel()
        listener = nil
        if isConnected {
            isConnected = false
            onDisconnected?()
        }
    }

    func send(_ data: Data) {
        guard let connection, isConnected else { return }
        connection.send(content: data, completion: .contentProcessed { _ in })
    }

    private func acceptConnection(_ newConn: NWConnection) {
        connection?.cancel()
        connection = newConn

        newConn.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                self.isConnected = true
                self.onConnected?()
                self.receiveLoop(on: newConn)
            case .failed, .cancelled:
                if self.connection === newConn {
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
        newConn.start(queue: queue)
    }

    private func receiveLoop(on conn: NWConnection) {
        conn.receive(minimumIncompleteLength: 1, maximumLength: 2048) { [weak self] data, _, isComplete, error in
            guard let self else { return }
            if let data, !data.isEmpty {
                for frame in self.decoder.feed(data) {
                    self.onFrame?(frame)
                }
            }
            if isComplete || error != nil {
                conn.cancel()
                return
            }
            if self.connection === conn {
                self.receiveLoop(on: conn)
            }
        }
    }
}
