import SwiftUI

struct HapticTelemetryHUD: View {
    @ObservedObject var transport: TransportManager
    @ObservedObject var state: ControllerState
    let onOpenSettings: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            // Active link pill
            HStack(spacing: 6) {
                Circle()
                    .fill(statusColor)
                    .frame(width: 8, height: 8)
                Text(transport.connectionStatusText)
                    .font(.system(size: 11, weight: .semibold, design: .rounded))
                    .foregroundColor(.white)
                    .lineLimit(1)
                if let rtt = transport.latencyMs {
                    Text("\(rtt)ms")
                        .font(.system(size: 10, weight: .bold, design: .monospaced))
                        .foregroundColor(.green)
                }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(Color.black.opacity(0.45))
            .clipShape(Capsule())
            .overlay(Capsule().stroke(DualSenseTheme.borderStroke, lineWidth: 1))

            // Game-Tuned Dual Motor Vibration Visualizer
            HStack(spacing: 8) {
                Image(systemName: state.gameVibrationActive ? "waveform.path.ecg" : "waveform")
                    .font(.system(size: 11, weight: .bold))
                    .foregroundColor(state.gameVibrationActive ? .cyan : .white.opacity(0.45))

                motorBar(label: "L", value: state.gameLargeMotor, color: .blue)
                motorBar(label: "R", value: state.gameSmallMotor, color: .cyan)
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(Color.black.opacity(0.45))
            .clipShape(Capsule())
            .overlay(Capsule().stroke(DualSenseTheme.borderStroke, lineWidth: 1))

            Button(action: onOpenSettings) {
                Image(systemName: "slider.horizontal.3")
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundColor(.white.opacity(0.85))
                    .padding(7)
                    .background(Color.black.opacity(0.45))
                    .clipShape(Circle())
                    .overlay(Circle().stroke(DualSenseTheme.borderStroke, lineWidth: 1))
            }
        }
    }

    private var statusColor: Color {
        switch transport.activeTransport {
        case .usb: return .green
        case .bluetooth: return .cyan
        case .wifi: return .blue
        case nil: return .orange
        }
    }

    private func motorBar(label: String, value: Double, color: Color) -> some View {
        HStack(spacing: 3) {
            Text(label)
                .font(.system(size: 9, weight: .bold, design: .monospaced))
                .foregroundColor(.white.opacity(0.6))
            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: 3)
                    .fill(Color.white.opacity(0.12))
                    .frame(width: 28, height: 6)
                RoundedRectangle(cornerRadius: 3)
                    .fill(color)
                    .frame(width: max(0, min(28, 28 * CGFloat(value))), height: 6)
            }
        }
    }
}
