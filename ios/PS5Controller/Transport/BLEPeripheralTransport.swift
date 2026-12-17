import CoreBluetooth
import Foundation

/// Advertises a custom DualSense Bridge GATT Peripheral so Windows PCs can
/// connect seamlessly over Bluetooth Low Energy without cables or Wi-Fi.
final class BLEPeripheralTransport: NSObject, CBPeripheralManagerDelegate {
    var onConnected: (() -> Void)?
    var onDisconnected: (() -> Void)?
    var onFrame: ((DecodedWireFrame) -> Void)?

    private let queue = DispatchQueue(label: "com.ps5controller.ble", qos: .userInteractive)
    private var manager: CBPeripheralManager?
    private var inputChar: CBMutableCharacteristic?
    private var hapticChar: CBMutableCharacteristic?
    private var subscribedCentrals: [CBCentral] = []
    private var pendingData: Data?

    private let serviceUUID = CBUUID(string: ProtocolConstants.bleServiceUUID)
    private let inputUUID = CBUUID(string: ProtocolConstants.bleInputCharUUID)
    private let hapticUUID = CBUUID(string: ProtocolConstants.bleHapticCharUUID)

    private(set) var isConnected = false

    func start() {
        guard manager == nil else { return }
        manager = CBPeripheralManager(delegate: self, queue: queue)
    }

    func stop() {
        manager?.stopAdvertising()
        manager?.removeAllServices()
        manager = nil
        subscribedCentrals.removeAll()
        if isConnected {
            isConnected = false
            onDisconnected?()
        }
    }

    func send(_ data: Data) {
        queue.async { [weak self] in
            self?.sendInternal(data)
        }
    }

    private func sendInternal(_ data: Data) {
        guard let manager, let inputChar, !subscribedCentrals.isEmpty else { return }
        let ok = manager.updateValue(data, for: inputChar, onSubscribedCentrals: subscribedCentrals)
        if !ok {
            pendingData = data
        }
    }

    // MARK: - CBPeripheralManagerDelegate

    func peripheralManagerDidUpdateState(_ peripheral: CBPeripheralManager) {
        guard peripheral.state == .poweredOn else {
            if isConnected {
                isConnected = false
                subscribedCentrals.removeAll()
                onDisconnected?()
            }
            return
        }

        let input = CBMutableCharacteristic(
            type: inputUUID,
            properties: [.notify],
            value: nil,
            permissions: [.readable]
        )
        let haptic = CBMutableCharacteristic(
            type: hapticUUID,
            properties: [.writeWithoutResponse, .write],
            value: nil,
            permissions: [.writeable]
        )
        self.inputChar = input
        self.hapticChar = haptic

        let service = CBMutableService(type: serviceUUID, primary: true)
        service.characteristics = [input, haptic]

        peripheral.removeAllServices()
        peripheral.add(service)
        peripheral.startAdvertising([
            CBAdvertisementDataServiceUUIDsKey: [serviceUUID],
            CBAdvertisementDataLocalNameKey: "PS5 Controller",
        ])
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, central: CBCentral, didSubscribeTo characteristic: CBCharacteristic) {
        if !subscribedCentrals.contains(where: { $0.identifier == central.identifier }) {
            subscribedCentrals.append(central)
        }
        if !isConnected {
            isConnected = true
            onConnected?()
        }
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, central: CBCentral, didUnsubscribeFrom characteristic: CBCharacteristic) {
        subscribedCentrals.removeAll(where: { $0.identifier == central.identifier })
        if subscribedCentrals.isEmpty && isConnected {
            isConnected = false
            onDisconnected?()
        }
    }

    func peripheralManagerIsReady(toUpdateSubscribers peripheral: CBPeripheralManager) {
        if let data = pendingData {
            pendingData = nil
            sendInternal(data)
        }
    }

    func peripheralManager(_ peripheral: CBPeripheralManager, didReceiveWrite requests: [CBATTRequest]) {
        for req in requests {
            if req.characteristic.uuid == hapticUUID, let value = req.value {
                if let haptic = HapticWireFrame.decode(from: value) {
                    onFrame?(.haptic(haptic))
                } else if let hello = HandshakeWireFrame.decode(from: value) {
                    onFrame?(.handshake(hello))
                }
            }
            if req.characteristic.properties.contains(.write) {
                peripheral.respond(to: req, withResult: .success)
            }
        }
    }
}
