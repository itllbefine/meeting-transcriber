import AVFoundation

struct Level {
    var peak: Float = 0
    var lastFrame: Int?
    mutating func observe(_ samples: [Float], frame: Int) {
        peak = max(peak, samples.reduce(Float(0)) { max($0, abs($1)) })
        lastFrame = frame
    }
    var decibels: Double { 20 * log10(max(Double(peak), 0.000001)) }
    func state(at frame: Int) -> String {
        guard let lastFrame else { return "waiting for audio buffers" }
        if frame - lastFrame > rate * 2 { return "no recent audio buffers" }
        if peak >= 1 { return "clipping" }
        return peak < 0.001 ? "quiet" : "audio detected"
    }
    func display(at frame: Int) -> String {
        guard let lastFrame else { return "  WAITING   " }
        guard frame - lastFrame <= rate * 2 else { return "  NO DATA   " }
        return bar
    }
    func toneFrequency(source: Source) -> Double {
        let strength = min(1, max(0, (decibels + 60) / 60))
        return (source == .mic ? 330.0 : 660.0) + strength * 220
    }
    var bar: String {
        let count = Int(min(12, max(0, (decibels + 60) / 5)))
        return String(repeating: "#", count: count) + String(repeating: "-", count: 12 - count)
    }
}

// Line commands preserve the terminal's normal editing and screen-reader navigation.
final class Commands {
    private let lock = NSLock()
    private var pending = [String]()
    func start() {
        DispatchQueue.global().async {
            while let line = readLine() {
                self.lock.withLock {
                    if self.pending.count < 16 { self.pending.append(line.lowercased().trimmingCharacters(in: .whitespaces)) }
                }
            }
        }
    }
    func take() -> [String] {
        lock.withLock {
            defer { pending.removeAll() }
            return pending
        }
    }
}

// Generate feedback inside this process so ScreenCaptureKit's process exclusion
// applies. Headphones are still necessary to avoid acoustic pickup by the mic.
final class LevelTone {
    private let engine = AVAudioEngine()
    private let player = AVAudioPlayerNode()
    private let format = AVAudioFormat(standardFormatWithSampleRate: 48000, channels: 1)!
    init() throws {
        engine.attach(player)
        engine.connect(player, to: engine.mainMixerNode, format: format)
        try engine.start()
        player.play()
    }
    func pulse(level: Level, source: Source, frame: Int) {
        guard let last = level.lastFrame, frame - last <= rate * 2 else { return }
        let frequency = level.toneFrequency(source: source)
        let count = 3840
        let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count))!
        buffer.frameLength = buffer.frameCapacity
        for i in 0..<count {
            let envelope = min(1, min(Double(i), Double(count - 1 - i)) / 240)
            buffer.floatChannelData![0][i] = Float(0.035 * envelope * sin(2 * .pi * frequency * Double(i) / 48000))
        }
        player.scheduleBuffer(buffer)
    }
    func stop() { player.stop(); engine.stop() }
    deinit { stop() }
}
