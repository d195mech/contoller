import SwiftUI

struct FaceButtonsView: View {
    @ObservedObject var state: ControllerState
    let onOptionalTap: () -> Void

    var body: some View {
        ZStack {
            Circle()
                .fill(DualSenseTheme.shellDark.opacity(0.7))
                .frame(width: 146, height: 146)
                .overlay(Circle().stroke(DualSenseTheme.borderStroke, lineWidth: 1))

            VStack(spacing: 42) {
                psButton(mask: .triangle, glyph: "△", color: DualSenseTheme.triangleGreen)
                psButton(mask: .cross, glyph: "✕", color: DualSenseTheme.crossBlue)
            }
            HStack(spacing: 42) {
                psButton(mask: .square, glyph: "□", color: DualSenseTheme.squarePink)
                psButton(mask: .circle, glyph: "○", color: DualSenseTheme.circleRed)
            }
        }
        .frame(width: 146, height: 146)
    }

    private func psButton(mask: ButtonMask, glyph: String, color: Color) -> some View {
        let isPressed = state.buttons.contains(mask)
        return ZStack {
            Circle()
                .fill(
                    LinearGradient(
                        colors: [
                            isPressed ? color.opacity(0.45) : DualSenseTheme.buttonSurface,
                            DualSenseTheme.shellDark,
                        ],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )
                .frame(width: 48, height: 48)
                .overlay(
                    Circle()
                        .stroke(isPressed ? color : DualSenseTheme.borderStroke, lineWidth: isPressed ? 2.2 : 1.2)
                )
                .shadow(color: isPressed ? color.opacity(0.55) : .black.opacity(0.5), radius: isPressed ? 8 : 3)

            Text(glyph)
                .font(.system(size: 21, weight: .bold, design: .rounded))
                .foregroundColor(isPressed ? .white : color)
        }
        .scaleEffect(isPressed ? 0.92 : 1.0)
        .animation(.easeOut(duration: 0.06), value: isPressed)
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { _ in
                    if !state.buttons.contains(mask) {
                        state.setButton(mask, pressed: true)
                        onOptionalTap()
                    }
                }
                .onEnded { _ in
                    state.setButton(mask, pressed: false)
                }
        )
    }
}
