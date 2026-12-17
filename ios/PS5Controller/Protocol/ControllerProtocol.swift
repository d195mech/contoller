import Foundation

enum ProtocolConstants {
    static let magic0: UInt8 = 0x50 // 'P'
    static let magic1: UInt8 = 0x35 // '5'
    static let version: UInt8 = 0x01
    static let udpPort: UInt16 = 51788
    static let usbTcpPort: UInt16 = 51789
    static let bonjourServiceType = "_ps5ctrl._udp"

    static let bleServiceUUID = "DS5B0001-5A5A-4E6D-B001-000000000001"
    static let bleInputCharUUID = "DS5B0002-5A5A-4E6D-B001-000000000001"
    static let bleHapticCharUUID = "DS5B0003-5A5A-4E6D-B001-000000000001"
}

enum WireMessageType: UInt8 {
    case input = 0x01
    case haptic = 0x02
    case handshake = 0x03

    var frameSize: Int {
        switch self {
        case .input: return 24
        case .haptic: return 16
        case .handshake: return 16
        }
    }
}

enum TransportKind: UInt8, CaseIterable {
    case usb = 1
    case bluetooth = 2
    case wifi = 3

    var displayName: String {
        switch self {
        case .usb: return "USB Cable"
        case .bluetooth: return "Bluetooth LE"
        case .wifi: return "Wi-Fi Auto"
        }
    }
}

struct ButtonMask: OptionSet {
    let rawValue: UInt32

    static let cross         = ButtonMask(rawValue: 1 << 0)
    static let circle        = ButtonMask(rawValue: 1 << 1)
    static let square        = ButtonMask(rawValue: 1 << 2)
    static let triangle      = ButtonMask(rawValue: 1 << 3)
    static let dpadUp        = ButtonMask(rawValue: 1 << 4)
    static let dpadDown      = ButtonMask(rawValue: 1 << 5)
    static let dpadLeft      = ButtonMask(rawValue: 1 << 6)
    static let dpadRight     = ButtonMask(rawValue: 1 << 7)
    static let l1            = ButtonMask(rawValue: 1 << 8)
    static let r1            = ButtonMask(rawValue: 1 << 9)
    static let l3            = ButtonMask(rawValue: 1 << 10)
    static let r3            = ButtonMask(rawValue: 1 << 11)
    static let create        = ButtonMask(rawValue: 1 << 12)
    static let options       = ButtonMask(rawValue: 1 << 13)
    static let ps            = ButtonMask(rawValue: 1 << 14)
    static let touchpadClick = ButtonMask(rawValue: 1 << 15)
    static let l2Digital     = ButtonMask(rawValue: 1 << 16)
    static let r2Digital     = ButtonMask(rawValue: 1 << 17)
    static let touchpadTouch = ButtonMask(rawValue: 1 << 18)
}

struct HapticFlags: OptionSet {
    let rawValue: UInt8

    static let gameVibrationActive = HapticFlags(rawValue: 1 << 0)
    static let transientSpike      = HapticFlags(rawValue: 1 << 1)
    static let testPatternMode     = HapticFlags(rawValue: 1 << 2)
}

struct InputWireFrame {
    var seq: UInt32
    var buttons: UInt32
    var lx: Int16
    var ly: Int16
    var rx: Int16
    var ry: Int16
    var l2: UInt8
    var r2: UInt8
    var touchX: UInt8
    var touchY: UInt8

    func encode() -> Data {
        var data = Data(capacity: 24)
        data.append(ProtocolConstants.magic0)
        data.append(ProtocolConstants.magic1)
        data.append(ProtocolConstants.version)
        data.append(WireMessageType.input.rawValue)
        data.appendLittleEndian(seq)
        data.appendLittleEndian(buttons)
        data.appendLittleEndian(lx)
        data.appendLittleEndian(ly)
        data.appendLittleEndian(rx)
        data.appendLittleEndian(ry)
        data.append(l2)
        data.append(r2)
        data.append(touchX)
        data.append(touchY)
        return data
    }
}

struct HapticWireFrame {
    let seq: UInt32
    let largeMotor: UInt8
    let smallMotor: UInt8
    let flags: HapticFlags
    let ledR: UInt8
    let ledG: UInt8
    let ledB: UInt8
    let timestampMs: UInt16

    static func decode(from data: Data) -> HapticWireFrame? {
        guard data.count >= 16,
              data[data.startIndex] == ProtocolConstants.magic0,
              data[data.startIndex + 1] == ProtocolConstants.magic1,
              data[data.startIndex + 2] == ProtocolConstants.version,
              data[data.startIndex + 3] == WireMessageType.haptic.rawValue
        else { return nil }

        let base = data.startIndex
        return HapticWireFrame(
            seq: data.readUInt32LE(at: base + 4),
            largeMotor: data[base + 8],
            smallMotor: data[base + 9],
            flags: HapticFlags(rawValue: data[base + 10]),
            ledR: data[base + 11],
            ledG: data[base + 12],
            ledB: data[base + 13],
            timestampMs: data.readUInt16LE(at: base + 14)
        )
    }
}

struct HandshakeWireFrame {
    let timestampMs: UInt32
    let role: UInt8
    let transport: UInt8
    let isAck: UInt8
    let gamepadMode: UInt8
    let reserved: UInt32

    func encode() -> Data {
        var data = Data(capacity: 16)
        data.append(ProtocolConstants.magic0)
        data.append(ProtocolConstants.magic1)
        data.append(ProtocolConstants.version)
        data.append(WireMessageType.handshake.rawValue)
        data.appendLittleEndian(timestampMs)
        data.append(role)
        data.append(transport)
        data.append(isAck)
        data.append(gamepadMode)
        data.appendLittleEndian(reserved)
        return data
    }

    static func decode(from data: Data) -> HandshakeWireFrame? {
        guard data.count >= 16,
              data[data.startIndex] == ProtocolConstants.magic0,
              data[data.startIndex + 1] == ProtocolConstants.magic1,
              data[data.startIndex + 2] == ProtocolConstants.version,
              data[data.startIndex + 3] == WireMessageType.handshake.rawValue
        else { return nil }

        let base = data.startIndex
        return HandshakeWireFrame(
            timestampMs: data.readUInt32LE(at: base + 4),
            role: data[base + 8],
            transport: data[base + 9],
            isAck: data[base + 10],
            gamepadMode: data[base + 11],
            reserved: data.readUInt32LE(at: base + 12)
        )
    }
}

enum DecodedWireFrame {
    case haptic(HapticWireFrame)
    case handshake(HandshakeWireFrame)
}

final class StreamWireDecoder {
    private var buffer = Data()

    func feed(_ chunk: Data) -> [DecodedWireFrame] {
        guard !chunk.isEmpty else { return [] }
        buffer.append(chunk)
        var results: [DecodedWireFrame] = []

        while buffer.count >= 4 {
            // Find "P5" magic header
            guard let magicIdx = findMagicIndex() else {
                if buffer.last == ProtocolConstants.magic0 {
                    buffer = Data([ProtocolConstants.magic0])
                } else {
                    buffer.removeAll(keepingCapacity: true)
                }
                break
            }
            if magicIdx > 0 {
                buffer.removeFirst(magicIdx)
            }
            guard buffer.count >= 4 else { break }

            let ver = buffer[2]
            let typeRaw = buffer[3]
            guard ver == ProtocolConstants.version,
                  let msgType = WireMessageType(rawValue: typeRaw) else {
                buffer.removeFirst(1)
                continue
            }

            let needed = msgType.frameSize
            guard buffer.count >= needed else { break }

            let frameData = Data(buffer.prefix(needed))
            buffer.removeFirst(needed)

            switch msgType {
            case .haptic:
                if let f = HapticWireFrame.decode(from: frameData) {
                    results.append(.haptic(f))
                }
            case .handshake:
                if let f = HandshakeWireFrame.decode(from: frameData) {
                    results.append(.handshake(f))
                }
            case .input:
                break
            }
        }
        return results
    }

    private func findMagicIndex() -> Int? {
        guard buffer.count >= 2 else { return nil }
        for i in 0..<(buffer.count - 1) {
            if buffer[i] == ProtocolConstants.magic0 && buffer[i + 1] == ProtocolConstants.magic1 {
                return i
            }
        }
        return nil
    }
}

private extension Data {
    mutating func appendLittleEndian<T: FixedWidthInteger>(_ value: T) {
        var le = value.littleEndian
        Swift.withUnsafeBytes(of: &le) { append(contentsOf: $0) }
    }

    func readUInt16LE(at offset: Int) -> UInt16 {
        let b0 = UInt16(self[offset])
        let b1 = UInt16(self[offset + 1]) << 8
        return b0 | b1
    }

    func readUInt32LE(at offset: Int) -> UInt32 {
        let b0 = UInt32(self[offset])
        let b1 = UInt32(self[offset + 1]) << 8
        let b2 = UInt32(self[offset + 2]) << 16
        let b3 = UInt32(self[offset + 3]) << 24
        return b0 | b1 | b2 | b3
    }
}
