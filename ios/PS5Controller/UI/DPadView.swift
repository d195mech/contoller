import SwiftUI

struct DPadView: View {
    @ObservedObject var state: ControllerState
    let accentColor: Color
    let onOptionalTap: () -> Void

    private let size: CGFloat = 132

    var body: some View {
        ZStack {
            // Circular recessed housing
            Circle()
                .fill(DualSenseTheme.shellDark.opacity(0.85))
                .frame(width: size, height: size)
                .overlay(Circle().stroke(DualSenseTheme.borderStroke, lineWidth: 1.2))

            // Four directional arms
            VStack(spacing: 28) {
                dpadArm(symbol: "chevron.up", active: state.buttons.contains(.dpadUp))
                dpadArm(symbol: "chevron.down", active: state.buttons.contains(.dpadDown))
            }
            HStack(spacing: 28) {
                dpadArm(symbol: "chevron.left", active: state.buttons.contains(.dpadLeft))
                dpadArm(symbol: "chevron.right", active: state.buttons.contains(.dpadRight))
            }

            Circle()
                .fill(Color.white.opacity(0.06))
                .frame(width: 24, height: 24)
        }
        .frame(width: size, height: size)
        .contentShape(Circle())
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { value in
                    updateDirection(at: value.location)
                }
                .onEnded { _ in
                    clearDirections()
                }
        )
    }

    private func dpadArm(symbol: String, active: Bool) -> some View {
        ZStack {
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(active ? accentColor.opacity(0.75) : DualSenseTheme.buttonSurface)
                .frame(width: 36, height: 36)
                .overlay(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .stroke(active ? accentColor : DualSenseTheme.borderStroke, lineWidth: 1.2)
                )
            Image(systemName: symbol)
                .font(.system(size: 13, weight: .bold))
                .foregroundColor(active ? .white : .white.opacity(0.72))
        }
    }

    private func updateDirection(at point: CGPoint) {
        let half = size / 2
        let dx = point.x - half
        let dy = point.y - half
        let dead: CGFloat = 14

        let up = dy < -dead
        let down = dy > dead
        let left = dx < -dead
        let right = dx > dead

        let prev = state.buttons
        state.setButton(.dpadUp, pressed: up)
        state.setButton(.dpadDown, pressed: down)
        state.setButton(.dpadLeft, pressed: left)
        state.setButton(.dpadRight, pressed: right)

        if state.buttons != prev && (!prev.contains(.dpadUp) && !prev.contains(.dpadDown) && !prev.contains(.dpadLeft) && !prev.contains(.dpadRight)) {
            onOptionalTap()
        }
    }

    private func clearDirections() {
        state.setButton(.dpadUp, pressed: false)
        state.setButton(.dpadDown, pressed: false)
        state.setButton(.dpadLeft, pressed: false)
        state.setButton(.dpadRight, pressed: false)
    }
}
