import SwiftUI

struct TouchpadView: View {
    @ObservedObject var state: ControllerState
    let onOptionalTap: () -> Void

    var body: some View {
        VStack(spacing: 10) {
            HStack(spacing: 16) {
                smallOvalButton(label: "CREATE", mask: .create)

                // Signature PS5 Touchpad with Lightbar border
                GeometryReader { geo in
                    ZStack {
                        RoundedRectangle(cornerRadius: 16, style: .continuous)
                            .fill(
                                LinearGradient(
                                    colors: [DualSenseTheme.shellLight, DualSenseTheme.shellDark],
                                    startPoint: .top,
                                    endPoint: .bottom
                                )
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: 16, style: .continuous)
                                    .stroke(state.lightbarColor.opacity(state.gameVibrationActive ? 0.95 : 0.6), lineWidth: 2)
                            )
                            .shadow(
                                color: state.lightbarColor.opacity(state.gameVibrationActive ? 0.55 : 0.22),
                                radius: state.gameVibrationActive ? 12 : 6
                            )

                        if state.touchpadActive {
                            Circle()
                                .fill(state.lightbarColor.opacity(0.6))
                                .frame(width: 24, height: 24)
                                .position(
                                    x: CGFloat(state.touchpadX) * geo.size.width,
                                    y: CGFloat(state.touchpadY) * geo.size.height
                                )
                        } else {
                            Text("TOUCHPAD")
                                .font(.system(size: 10, weight: .semibold, design: .rounded))
                                .tracking(2)
                                .foregroundColor(.white.opacity(0.28))
                        }
                    }
                    .contentShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                    .gesture(
                        DragGesture(minimumDistance: 0)
                            .onChanged { value in
                                if !state.touchpadActive {
                                    state.touchpadActive = true
                                    onOptionalTap()
                                }
                                state.touchpadX = min(1.0, max(0.0, Double(value.location.x / max(1, geo.size.width))))
                                state.touchpadY = min(1.0, max(0.0, Double(value.location.y / max(1, geo.size.height))))
                            }
                            .onEnded { _ in
                                state.touchpadActive = false
                            }
                    )
                }
                .frame(width: 176, height: 84)

                smallOvalButton(label: "OPTIONS", mask: .options)
            }

            // Center PlayStation Home Button
            let psPressed = state.buttons.contains(.ps)
            ZStack {
                Circle()
                    .fill(psPressed ? DualSenseTheme.psBlue : DualSenseTheme.buttonSurface)
                    .frame(width: 40, height: 40)
                    .overlay(Circle().stroke(psPressed ? Color.white : DualSenseTheme.borderStroke, lineWidth: 1.4))
                Image(systemName: "gamecontroller.fill")
                    .font(.system(size: 16, weight: .bold))
                    .foregroundColor(.white)
            }
            .scaleEffect(psPressed ? 0.92 : 1.0)
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { _ in
                        if !state.buttons.contains(.ps) {
                            state.setButton(.ps, pressed: true)
                            onOptionalTap()
                        }
                    }
                    .onEnded { _ in
                        state.setButton(.ps, pressed: false)
                    }
            )
        }
    }

    private func smallOvalButton(label: String, mask: ButtonMask) -> some View {
        let active = state.buttons.contains(mask)
        return VStack(spacing: 4) {
            Capsule()
                .fill(active ? DualSenseTheme.psBlue : DualSenseTheme.buttonSurface)
                .frame(width: 24, height: 34)
                .overlay(Capsule().stroke(DualSenseTheme.borderStroke, lineWidth: 1.1))
            Text(label)
                .font(.system(size: 8, weight: .bold, design: .rounded))
                .foregroundColor(.white.opacity(0.55))
        }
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
