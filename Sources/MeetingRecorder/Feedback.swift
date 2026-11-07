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
    func tone(at frame: Int) -> (frequency: Double, interval: Double) {
        let recent = lastFrame.map { frame - $0 <= rate * 2 } ?? false
        let strength = recent ? min(1, max(0, (decibels + 60) / 60)) : 0
        return (330 + strength * 550, 1.5 - strength * 1.25)
    }
    var bar: String {
        let count = Int(min(12, max(0, (decibels + 60) / 5)))
        return String(repeating: "#", count: count) + String(repeating: "-", count: 12 - count)
    }
}

// Plain mode keeps native line editing. Meter mode owns input echo so redraws
// can preserve the command being typed on the same terminal line.
final class Commands {
    private let lock = NSLock()
    private var pending = [String]()
    private var savedTerminal: termios?
    private(set) var draft = ""
    private var escaping = false
    private var escapeStarted = false

    func start(visual: Bool = false) throws {
        if visual {
            var settings = termios()
            guard tcgetattr(STDIN_FILENO, &settings) == 0 else {
                throw Failure("Unable to read terminal settings.")
            }
            savedTerminal = settings
            settings.c_lflag &= ~tcflag_t(ICANON | ECHO)
            guard tcsetattr(STDIN_FILENO, TCSANOW, &settings) == 0 else {
                throw Failure("Unable to configure terminal input.")
            }
        } else {
            DispatchQueue.global().async {
                while let line = readLine() {
                    self.lock.withLock {
                        if self.pending.count < 16 { self.pending.append(line.lowercased().trimmingCharacters(in: .whitespaces)) }
                    }
                }
            }
        }
    }

    func restore() {
        if var settings = savedTerminal {
            tcsetattr(STDIN_FILENO, TCSANOW, &settings)
            savedTerminal = nil
        }
    }
    deinit { restore() }

    func take() -> [String] {
        if savedTerminal != nil {
            var descriptor = pollfd(fd: STDIN_FILENO, events: Int16(POLLIN), revents: 0)
            // Bound work so pasted input cannot starve recording.
            for _ in 0..<256 {
                guard poll(&descriptor, 1, 0) > 0, descriptor.revents & Int16(POLLIN) != 0 else { break }
                var byte: UInt8 = 0
                guard read(STDIN_FILENO, &byte, 1) == 1 else { break }
                accept(byte)
            }
        }
        return lock.withLock {
            defer { pending.removeAll() }
            return pending
        }
    }

    private func accept(_ byte: UInt8) {
        if escaping {
            if !escapeStarted && (byte == 91 || byte == 79) {
                escapeStarted = true
            } else if !escapeStarted || (64...126).contains(byte) {
                escaping = false
            }
            return
        }
        switch byte {
        case 27:
            escaping = true
            escapeStarted = false
        case 10, 13:
            if pending.count < 16 { pending.append(draft.lowercased().trimmingCharacters(in: .whitespaces)) }
            draft = ""
        case 8, 127:
            if !draft.isEmpty { draft.removeLast() }
        case 21: draft = "" // Control-U
        case 23: // Control-W
            while draft.last == " " { draft.removeLast() }
            while let last = draft.last, last != " " { draft.removeLast() }
        case 18: break // Control-R redraws automatically
        case 32...126:
            if draft.count < 64 { draft.append(Character(UnicodeScalar(byte))) }
        default: break
        }
    }

    func render(_ meters: String) {
        var size = winsize()
        _ = ioctl(STDOUT_FILENO, TIOCGWINSZ, &size)
        let width = max(1, Int(size.ws_col == 0 ? 80 : size.ws_col) - 1)
        let prompt = " > " + draft
        let available = max(0, width - prompt.count)
        let line = String(meters.prefix(available)) + prompt
        print("\r\u{001B}[2K" + String(line.suffix(width)), terminator: "")
        fflush(stdout)
    }
}

// Generate feedback inside this process so ScreenCaptureKit's process exclusion
// applies. Headphones are still necessary to avoid acoustic pickup by the mic.
final class LevelTone {
    private let engine = AVAudioEngine()
    private let player = AVAudioPlayerNode()
    private let format = AVAudioFormat(standardFormatWithSampleRate: 48000, channels: 1)!
    private var lastPulseFrame: Int?
    init() throws {
        engine.attach(player)
        engine.connect(player, to: engine.mainMixerNode, format: format)
        try engine.start()
        player.play()
    }
    func pulse(level: Level, frame: Int) {
        let cue = level.tone(at: frame)
        if let last = lastPulseFrame, Double(frame - last) / Double(rate) < cue.interval { return }
        lastPulseFrame = frame
        let frequency = cue.frequency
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
