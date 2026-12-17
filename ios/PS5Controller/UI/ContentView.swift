import SwiftUI

struct ContentView: View {
    @StateObject private var state: ControllerState
    private let hapticEngine: GameHapticEngine
    @StateObject private var transport: TransportManager

    @State private var showSettings = false

    init() {
        let controllerState = ControllerState()
        let engine = GameHapticEngine()
        self.hapticEngine = engine
        _state = StateObject(wrappedValue: controllerState)
        _transport = StateObject(wrappedValue: TransportManager(controllerState: controllerState, hapticEngine: engine))
    }

    private func optionalTap() {
        if state.localButtonClickEnabled {
            hapticEngine.playOptionalButtonTap()
        }
    }

    var body: some View {
        ZStack {
            LinearGradient(
                colors: [DualSenseTheme.backgroundTop, DualSenseTheme.backgroundBottom],
                startPoint: .top,
                endPoint: .bottom
            )
            .ignoresSafeArea()

            // Subtle DualSense curved grip glow
            RoundedRectangle(cornerRadius: 48, style: .continuous)
                .fill(DualSenseTheme.shellDark.opacity(0.35))
                .overlay(
                    RoundedRectangle(cornerRadius: 48, style: .continuous)
                        .stroke(state.lightbarColor.opacity(0.18), lineWidth: 1.5)
                )
                .padding(.horizontal, 12)
                .padding(.vertical, 6)

            VStack(spacing: 10) {
                // Top Shoulder Row + Live Connection/Vibration HUD
                HStack(alignment: .center) {
                    ShoulderTriggerCluster(
                        sideLabel: "L",
                        bumperLabel: "L1",
                        bumperMask: .l1,
                        triggerValue: $state.leftTrigger,
                        state: state,
                        accentColor: state.lightbarColor,
                        onOptionalTap: optionalTap
                    )

                    Spacer()

                    HapticTelemetryHUD(
                        transport: transport,
                        state: state,
                        onOpenSettings: { showSettings = true }
                    )

                    Spacer()

                    ShoulderTriggerCluster(
                        sideLabel: "R",
                        bumperLabel: "R1",
                        bumperMask: .r1,
                        triggerValue: $state.rightTrigger,
                        state: state,
                        accentColor: state.lightbarColor,
                        onOptionalTap: optionalTap
                    )
                }
                .padding(.horizontal, 24)
                .padding(.top, 8)

                Spacer(minLength: 4)

                // Main DualSense Ergonomic Face Layout
                HStack(alignment: .center, spacing: 18) {
                    // Left Side: D-Pad + Left Stick
                    VStack(spacing: 12) {
                        DPadView(state: state, accentColor: state.lightbarColor, onOptionalTap: optionalTap)
                        AnalogStickView(
                            label: "L3",
                            xValue: $state.leftStickX,
                            yValue: $state.leftStickY,
                            isClickPressed: Binding(
                                get: { state.buttons.contains(.l3) },
                                set: { state.setButton(.l3, pressed: $0) }
                            ),
                            accentColor: state.lightbarColor,
                            onOptionalClickFeedback: optionalTap
                        )
                    }

                    Spacer()

                    // Center: Create / Touchpad / Options / PS Button
                    TouchpadView(state: state, onOptionalTap: optionalTap)

                    Spacer()

                    // Right Side: Face Buttons + Right Stick
                    VStack(spacing: 12) {
                        FaceButtonsView(state: state, onOptionalTap: optionalTap)
                        AnalogStickView(
                            label: "R3",
                            xValue: $state.rightStickX,
                            yValue: $state.rightStickY,
                            isClickPressed: Binding(
                                get: { state.buttons.contains(.r3) },
                                set: { state.setButton(.r3, pressed: $0) }
                            ),
                            accentColor: state.lightbarColor,
                            onOptionalClickFeedback: optionalTap
                        )
                    }
                }
                .padding(.horizontal, 28)
                .padding(.bottom, 10)
            }
        }
        .statusBarHidden(true)
        .persistentSystemOverlays(.hidden)
        .onAppear {
            UIApplication.shared.isIdleTimerDisabled = true
            transport.start()
        }
        .onDisappear {
            UIApplication.shared.isIdleTimerDisabled = false
            transport.stop()
        }
        .sheet(isPresented: $showSettings) {
            SettingsSheetView(state: state, transport: transport)
        }
    }
}

struct SettingsSheetView: View {
    @ObservedObject var state: ControllerState
    @ObservedObject var transport: TransportManager
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationView {
            Form {
                Section("Connection (Seamless Auto-Connect)") {
                    HStack {
                        Text("Active Link")
                        Spacer()
                        Text(transport.connectionStatusText)
                            .foregroundColor(.secondary)
                    }
                    HStack {
                        TextField("Manual PC IP (optional, e.g. 192.168.1.50)", text: $transport.manualPCAddress)
                            .keyboardType(.decimalPad)
                        Button("Connect") {
                            transport.applyManualWiFiHost()
                        }
                    }
                    Text("Plug USB cable for <2ms usbmuxd link, pair over Bluetooth LE, or keep both on the same Wi-Fi for automatic Bonjour discovery.")
                        .font(.caption)
                        .foregroundColor(.secondary)
                }

                Section("Game-Tuned Vibration (CoreHaptics)") {
                    Toggle("Enable PC Game Vibration", isOn: $state.gameHapticsEnabled)
                    VStack(alignment: .leading) {
                        Text("Vibration Strength: \(Int(state.hapticGain * 100))%")
                        Slider(value: $state.hapticGain, in: 0.2...1.5, step: 0.05)
                    }
                    Toggle("Local Button Tap Feedback (Optional)", isOn: $state.localButtonClickEnabled)
                    Text("By default, vibration is 100% controlled by your PC game (e.g. Asphalt 8 road textures, drift, nitro, crashes) when Vibration is ON in game settings.")
                        .font(.caption)
                        .foregroundColor(.secondary)
                }

                Section("Analog Sticks") {
                    VStack(alignment: .leading) {
                        Text("Stick Deadzone: \(Int(state.stickDeadzone * 100))%")
                        Slider(value: $state.stickDeadzone, in: 0.0...0.20, step: 0.01)
                    }
                }
            }
            .navigationTitle("Controller Settings")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
    }
}
