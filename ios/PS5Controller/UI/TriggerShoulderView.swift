import SwiftUI

struct ShoulderTriggerCluster: View {
    let sideLabel: String
    let bumperLabel: String
    let bumperMask: ButtonMask
    @Binding var triggerValue: Double
    @ObservedObject var state: ControllerState
    let accentColor: Color
    let onOptionalTap: () -> Void

    @State private var isDraggingTrigger = false

    var body: some View {
        HStack(spacing: 8) {
            if sideLabel == "L" {
                triggerPad
                bumperButton
            } else {
                bumperButton
                triggerPad
            }
        }
    }

    private var bumperButton: some View {
        let active = state.buttons.contains(bumperMask)
        return Text(bumperLabel)
            .font(.system(size: 13, weight: .bold, design: .rounded))
            .foregroundColor(active ? .white : .white.opacity(0.85))
            .frame(width: 68, height: 36)
            .background(
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .fill(active ? accentColor.opacity(0.75) : DualSenseTheme.buttonSurface)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .stroke(active ? accentColor : DualSenseTheme.borderStroke, lineWidth: 1.2)
            )
            .scaleEffect(active ? 0.94 : 1.0)
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { _ in
                        if !state.buttons.contains(bumperMask) {
                            state.setButton(bumperMask, pressed: true)
                            onOptionalTap()
                        }
                    }
                    .onEnded { _ in
                        state.setButton(bumperMask, pressed: false)
                    }
            )
    }

    private var triggerPad: some View {
        let label = sideLabel == "L" ? "L2" : "R2"
        let pct = Int((triggerValue * 100).rounded())
        return ZStack(alignment: .bottom) {
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(DualSenseTheme.buttonSurface)

            GeometryReader { geo in
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(accentColor.opacity(0.65))
                    .frame(height: geo.size.height * CGFloat(triggerValue))
                    .frame(maxHeight: .infinity, alignment: .bottom)
            }
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))

            HStack(spacing: 4) {
                Text(label)
                    .font(.system(size: 13, weight: .bold, design: .rounded))
                if triggerValue > 0.02 {
                    Text("\(pct)%")
                        .font(.system(size: 10, weight: .semibold, design: .monospaced))
                }
            }
            .foregroundColor(.white)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .frame(width: 96, height: 38)
        .overlay(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .stroke(triggerValue > 0.05 ? accentColor : DualSenseTheme.borderStroke, lineWidth: 1.3)
        )
        .contentShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .gesture(
            DragGesture(minimumDistance: 0)
                .onChanged { value in
                    if !isDraggingTrigger {
                        isDraggingTrigger = true
                        onOptionalTap()
                    }
                    // Tap engages 100% instantly; dragging vertically modulates analog pressure
                    if abs(value.translation.height) < 6 {
                        triggerValue = 1.0
                    } else {
                        let normalized = min(1.0, max(0.15, Double(value.location.y / 38.0)))
                        triggerValue = normalized
                    }
                }
                .onEnded { _ in
                    isDraggingTrigger = false
                    triggerValue = 0.0
                }
        )
    }
}
