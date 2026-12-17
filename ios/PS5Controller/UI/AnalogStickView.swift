import SwiftUI

struct AnalogStickView: View {
    let label: String
    @Binding var xValue: Double
    @Binding var yValue: Double
    @Binding var isClickPressed: Bool
    let accentColor: Color
    let onOptionalClickFeedback: () -> Void

    @State private var knobOffset: CGSize = .zero
    @State private var isDragging = false

    private let outerRadius: CGFloat = 58
    private let knobRadius: CGFloat = 27

    var body: some View {
        VStack(spacing: 6) {
            ZStack {
                // Base recessed socket
                Circle()
                    .fill(
                        RadialGradient(
                            colors: [Color.black.opacity(0.75), DualSenseTheme.shellDark],
                            center: .center,
                            startRadius: 8,
                            endRadius: outerRadius
                        )
                    )
                    .frame(width: outerRadius * 2, height: outerRadius * 2)
                    .overlay(
                        Circle()
                            .stroke(
                                isDragging ? accentColor.opacity(0.85) : DualSenseTheme.borderStroke,
                                lineWidth: isDragging ? 2 : 1.2
                            )
                    )
                    .shadow(color: isDragging ? accentColor.opacity(0.28) : .clear, radius: 10)

                // Subtle crosshair guides
                Circle()
                    .stroke(Color.white.opacity(0.06), lineWidth: 1)
                    .frame(width: outerRadius * 1.15, height: outerRadius * 1.15)

                // Thumb cap
                Circle()
                    .fill(
                        LinearGradient(
                            colors: [
                                isClickPressed ? DualSenseTheme.buttonPressed : Color(white: 0.24),
                                Color(white: 0.11),
                            ],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        )
                    )
                    .frame(width: knobRadius * 2, height: knobRadius * 2)
                    .overlay(
                        Circle()
                            .stroke(isClickPressed ? accentColor : Color.white.opacity(0.25), lineWidth: isClickPressed ? 2 : 1)
                    )
                    .overlay(
                        Circle()
                            .stroke(Color.white.opacity(0.08), lineWidth: 4)
                            .padding(6)
                    )
                    .shadow(color: .black.opacity(0.65), radius: 6, y: 3)
                    .offset(knobOffset)
            }
            .contentShape(Circle())
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { value in
                        isDragging = true
                        let center = CGPoint(x: outerRadius, y: outerRadius)
                        let dx = value.location.x - center.x
                        let dy = value.location.y - center.y
                        let maxTravel = outerRadius - knobRadius * 0.45
                        let dist = hypot(dx, dy)
                        let clampedDist = min(dist, maxTravel)
                        let angle = atan2(dy, dx)

                        let cx = dist > 0 ? cos(angle) * clampedDist : 0
                        let cy = dist > 0 ? sin(angle) * clampedDist : 0
                        knobOffset = CGSize(width: cx, height: cy)

                        // Gamepad Y convention: +1.0 = UP, -1.0 = DOWN
                        xValue = Double(cx / maxTravel)
                        yValue = Double(-cy / maxTravel)
                    }
                    .onEnded { _ in
                        isDragging = false
                        withAnimation(.spring(response: 0.16, dampingFraction: 0.72)) {
                            knobOffset = .zero
                        }
                        xValue = 0.0
                        yValue = 0.0
                    }
            )

            // Dedicated L3 / R3 press pill right under stick
            Text(label)
                .font(.system(size: 10, weight: .bold, design: .rounded))
                .foregroundColor(isClickPressed ? .white : .white.opacity(0.65))
                .padding(.horizontal, 12)
                .padding(.vertical, 4)
                .background(isClickPressed ? accentColor.opacity(0.75) : DualSenseTheme.buttonSurface)
                .clipShape(Capsule())
                .overlay(Capsule().stroke(DualSenseTheme.borderStroke, lineWidth: 1))
                .gesture(
                    DragGesture(minimumDistance: 0)
                        .onChanged { _ in
                            if !isClickPressed {
                                isClickPressed = true
                                onOptionalClickFeedback()
                            }
                        }
                        .onEnded { _ in
                            isClickPressed = false
                        }
                )
        }
    }
}
