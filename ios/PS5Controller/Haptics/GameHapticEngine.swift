import CoreHaptics
import Foundation
import UIKit

/// Dual-channel CoreHaptics engine that translates PC game force-feedback
/// (XInput/DualShock large + small motors) into continuous road/engine textures
/// and crisp transient impacts on the iPhone Taptic Engine.
final class GameHapticEngine {
    private var engine: CHHapticEngine?
    private var lowFreqPlayer: CHHapticAdvancedPatternPlayer?
    private var highFreqPlayer: CHHapticAdvancedPatternPlayer?
    private var isEngineRunning = false
    private var isPrepared = false

    private let queue = DispatchQueue(label: "com.ps5controller.haptics", qos: .userInteractive)
    private var watchdogTimer: DispatchSourceTimer?
    private var lastFrameDate = Date.distantPast
    private var prevSmallMotor: UInt8 = 0

    var supportsCoreHaptics: Bool {
        CHHapticEngine.capabilitiesForHardware().supportsHaptics
    }

    func prepare() {
        queue.async { [weak self] in
            self?.setupEngineIfNeeded()
        }
    }

    func stopAll() {
        queue.async { [weak self] in
            self?.silencePlayers()
            self?.prevSmallMotor = 0
        }
    }

    /// Apply a HapticWireFrame received directly from the PC game.
    func applyGameHaptics(frame: HapticWireFrame, enabled: Bool, gain: Double) {
        queue.async { [weak self] in
            guard let self else { return }
            self.lastFrameDate = Date()

            if !enabled || (frame.largeMotor == 0 && frame.smallMotor == 0) {
                self.silencePlayers()
                self.prevSmallMotor = 0
                return
            }

            self.setupEngineIfNeeded()
            guard self.isEngineRunning else { return }

            let normLarge = min(1.0, max(0.0, Double(frame.largeMotor) / 255.0))
            let normSmall = min(1.0, max(0.0, Double(frame.smallMotor) / 255.0))

            // Perceptual power curve: makes subtle Asphalt 8 road textures (10-30% motor) feel rich
            let clampedGain = min(1.5, max(0.1, gain))
            let lowIntensity = Float(min(1.0, pow(normLarge, 0.72) * clampedGain))
            let highIntensity = Float(min(1.0, pow(normSmall, 0.75) * clampedGain))

            // Low channel: warm heavy rumble (sharpness 0.16..0.36)
            let lowSharpness = Float(0.16 + 0.20 * normLarge)
            // High channel: crisp road/gravel/skid texture (sharpness 0.75..0.98)
            let highSharpness = Float(0.75 + 0.23 * normSmall)

            do {
                try self.lowFreqPlayer?.sendParameters([
                    CHHapticDynamicParameter(parameterID: .hapticIntensityControl, value: lowIntensity, relativeTime: 0),
                    CHHapticDynamicParameter(parameterID: .hapticSharpnessControl, value: lowSharpness, relativeTime: 0),
                ], atTime: CHHapticTimeImmediate)

                try self.highFreqPlayer?.sendParameters([
                    CHHapticDynamicParameter(parameterID: .hapticIntensityControl, value: highIntensity, relativeTime: 0),
                    CHHapticDynamicParameter(parameterID: .hapticSharpnessControl, value: highSharpness, relativeTime: 0),
                ], atTime: CHHapticTimeImmediate)

                // Fire transient impact impulse on collisions, curbs, or gear shifts
                let deltaSmall = Int(frame.smallMotor) - Int(self.prevSmallMotor)
                if frame.flags.contains(.transientSpike) || deltaSmall >= 44 {
                    self.playTransientImpact(intensity: max(0.45, highIntensity), sharpness: 0.92)
                }
            } catch {
                self.isEngineRunning = false
                self.setupEngineIfNeeded()
            }

            self.prevSmallMotor = frame.smallMotor
        }
    }

    /// Optional subtle UI click (only used if user explicitly toggles localButtonClickEnabled ON).
    func playOptionalButtonTap() {
        let generator = UIImpactFeedbackGenerator(style: .light)
        generator.impactOccurred(intensity: 0.4)
    }

    private func setupEngineIfNeeded() {
        guard supportsCoreHaptics else { return }

        if engine == nil {
            do {
                let eng = try CHHapticEngine()
                eng.playsHapticsOnly = true
                eng.isAutoShutdownEnabled = false

                eng.stoppedHandler = { [weak self] _ in
                    self?.queue.async {
                        self?.isEngineRunning = false
                    }
                }
                eng.resetHandler = { [weak self] in
                    self?.queue.async {
                        self?.isEngineRunning = false
                        self?.isPrepared = false
                        self?.setupEngineIfNeeded()
                    }
                }
                engine = eng
            } catch {
                return
            }
        }

        guard let engine else { return }

        if !isEngineRunning {
            do {
                try engine.start()
                isEngineRunning = true
            } catch {
                isEngineRunning = false
                return
            }
        }

        if !isPrepared {
            do {
                lowFreqPlayer = try makeContinuousLoopPlayer(engine: engine, initialSharpness: 0.22)
                highFreqPlayer = try makeContinuousLoopPlayer(engine: engine, initialSharpness: 0.85)
                try lowFreqPlayer?.start(atTime: CHHapticTimeImmediate)
                try highFreqPlayer?.start(atTime: CHHapticTimeImmediate)
                isPrepared = true
                startWatchdog()
            } catch {
                isPrepared = false
            }
        }
    }

    private func makeContinuousLoopPlayer(engine: CHHapticEngine, initialSharpness: Float) throws -> CHHapticAdvancedPatternPlayer {
        let event = CHHapticEvent(
            eventType: .hapticContinuous,
            parameters: [
                CHHapticEventParameter(parameterID: .hapticIntensity, value: 1.0),
                CHHapticEventParameter(parameterID: .hapticSharpness, value: initialSharpness),
            ],
            relativeTime: 0,
            duration: 3600
        )
        let pattern = try CHHapticPattern(events: [event], parameters: [])
        let player = try engine.makeAdvancedPlayer(with: pattern)
        player.loopEnabled = true
        // Start silent until PC game sends non-zero vibration
        try player.sendParameters([
            CHHapticDynamicParameter(parameterID: .hapticIntensityControl, value: 0.0, relativeTime: 0),
        ], atTime: CHHapticTimeImmediate)
        return player
    }

    private func playTransientImpact(intensity: Float, sharpness: Float) {
        guard let engine, isEngineRunning else { return }
        do {
            let event = CHHapticEvent(
                eventType: .hapticTransient,
                parameters: [
                    CHHapticEventParameter(parameterID: .hapticIntensity, value: min(1.0, intensity)),
                    CHHapticEventParameter(parameterID: .hapticSharpness, value: min(1.0, sharpness)),
                ],
                relativeTime: 0
            )
            let pattern = try CHHapticPattern(events: [event], parameters: [])
            let player = try engine.makePlayer(with: pattern)
            try player.start(atTime: CHHapticTimeImmediate)
        } catch {
            // Non-fatal
        }
    }

    private func silencePlayers() {
        let zeroParam = [CHHapticDynamicParameter(parameterID: .hapticIntensityControl, value: 0.0, relativeTime: 0)]
        try? lowFreqPlayer?.sendParameters(zeroParam, atTime: CHHapticTimeImmediate)
        try? highFreqPlayer?.sendParameters(zeroParam, atTime: CHHapticTimeImmediate)
    }

    private func startWatchdog() {
        guard watchdogTimer == nil else { return }
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now() + 0.5, repeating: 0.5)
        timer.setEventHandler { [weak self] in
            guard let self else { return }
            if Date().timeIntervalSince(self.lastFrameDate) > 1.8 {
                self.silencePlayers()
            }
        }
        timer.resume()
        watchdogTimer = timer
    }
}
