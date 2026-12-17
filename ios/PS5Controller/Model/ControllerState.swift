import Combine
import Foundation
import SwiftUI

final class ControllerState: ObservableObject {
    // Digital buttons bitmask
    @Published var buttons: ButtonMask = []

    // Normalized stick positions (-1.0 ... 1.0)
    // Y follows standard gamepad convention: +1.0 = UP, -1.0 = DOWN
    @Published var leftStickX: Double = 0.0
    @Published var leftStickY: Double = 0.0
    @Published var rightStickX: Double = 0.0
    @Published var rightStickY: Double = 0.0

    // Analog triggers (0.0 ... 1.0)
    @Published var leftTrigger: Double = 0.0
    @Published var rightTrigger: Double = 0.0

    // Touchpad normalized (0.0 ... 1.0)
    @Published var touchpadActive: Bool = false
    @Published var touchpadX: Double = 0.5
    @Published var touchpadY: Double = 0.5

    // Telemetry from PC Game
    @Published var gameLargeMotor: Double = 0.0   // 0.0 ... 1.0
    @Published var gameSmallMotor: Double = 0.0   // 0.0 ... 1.0
    @Published var gameVibrationActive: Bool = false
    @Published var lightbarColor: Color = Color(red: 0.0, green: 0.44, blue: 1.0)

    // User preferences
    @Published var gameHapticsEnabled: Bool = true
    @Published var hapticGain: Double = 1.0
    @Published var stickDeadzone: Double = 0.06
    @Published var localButtonClickEnabled: Bool = false // Off by default so vibration is strictly PC-game tuned

    func setButton(_ mask: ButtonMask, pressed: Bool) {
        if pressed {
            if !buttons.contains(mask) {
                buttons.insert(mask)
            }
        } else {
            if buttons.contains(mask) {
                buttons.remove(mask)
            }
        }
    }

    func toWireFrame(seq: UInt32) -> InputWireFrame {
        let lx = Int16(clamping: Int((applyDeadzone(leftStickX) * 32767.0).rounded()))
        let ly = Int16(clamping: Int((applyDeadzone(leftStickY) * 32767.0).rounded()))
        let rx = Int16(clamping: Int((applyDeadzone(rightStickX) * 32767.0).rounded()))
        let ry = Int16(clamping: Int((applyDeadzone(rightStickY) * 32767.0).rounded()))

        let l2Byte = UInt8(clamping: Int((leftTrigger * 255.0).rounded()))
        let r2Byte = UInt8(clamping: Int((rightTrigger * 255.0).rounded()))

        var mask = buttons
        if l2Byte > 20 { mask.insert(.l2Digital) } else if !buttons.contains(.l2Digital) { mask.remove(.l2Digital) }
        if r2Byte > 20 { mask.insert(.r2Digital) } else if !buttons.contains(.r2Digital) { mask.remove(.r2Digital) }
        if touchpadActive { mask.insert(.touchpadTouch) } else { mask.remove(.touchpadTouch) }

        let tx = touchpadActive ? UInt8(clamping: Int((touchpadX * 255.0).rounded())) : 0
        let ty = touchpadActive ? UInt8(clamping: Int((touchpadY * 255.0).rounded())) : 0

        return InputWireFrame(
            seq: seq,
            buttons: mask.rawValue,
            lx: lx,
            ly: ly,
            rx: rx,
            ry: ry,
            l2: l2Byte,
            r2: r2Byte,
            touchX: tx,
            touchY: ty
        )
    }

    private func applyDeadzone(_ value: Double) -> Double {
        let mag = abs(value)
        if mag < stickDeadzone { return 0.0 }
        let scaled = (mag - stickDeadzone) / (1.0 - stickDeadzone)
        return (value < 0 ? -scaled : scaled).clamped(to: -1.0...1.0)
    }
}

private extension Comparable {
    func clamped(to range: ClosedRange<Self>) -> Self {
        min(max(self, range.lowerBound), range.upperBound)
    }
}
