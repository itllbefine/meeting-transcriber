import AVFoundation
import ScreenCaptureKit

final class StopFlag {
    private let lock = NSLock()
    private var stopped = false
    func stop() { lock.withLock { stopped = true } }
    var requested: Bool { lock.withLock { stopped } }
}

@main struct CLI {
    static func main() async {
        do {
            let args = Array(CommandLine.arguments.dropFirst())
            if args == ["--help"] || args.isEmpty {
                print("Usage: meeting-recorder record [output-directory]\nPress Control-C to finish. Default directory: recordings")
                return
            }
            guard args.first == "record", args.count <= 2 else { throw Failure("Use meeting-recorder --help.") }
            try await record(parent: URL(fileURLWithPath: args.count == 2 ? args[1] : "recordings"))
        } catch {
            FileHandle.standardError.write(Data("Recording error: \(error.localizedDescription)\n".utf8))
            exit(1)
        }
    }

    static func record(parent: URL) async throws {
        guard await AVCaptureDevice.requestAccess(for: .audio) else {
            throw Failure("Allow Microphone access for the launching app in System Settings > Privacy & Security, then relaunch.")
        }
        let content: SCShareableContent
        do { content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true) }
        catch { throw Failure("Check Screen & System Audio Recording permission for the launching app and relaunch. \(error.localizedDescription)") }
        guard let display = content.displays.first else { throw Failure("No active display for system capture.") }
        let route = try routes()
        let session = try Session(parent: parent)
        session.routes = route
        let sink = Capture(session)
        let config = SCStreamConfiguration()
        config.capturesAudio = true
        config.captureMicrophone = true
        config.excludesCurrentProcessAudio = true
        config.sampleRate = rate
        config.channelCount = 2
        let stream = SCStream(filter: SCContentFilter(display: display, excludingWindows: []),
                              configuration: config, delegate: sink)
        let stop = StopFlag()
        let signals = [SIGINT, SIGTERM].map { number in
            signal(number, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: number, queue: .global())
            source.setEventHandler { stop.stop() }
            source.resume()
            return source
        }
        defer { signals.forEach { $0.cancel() } }
        var running = false
        do {
            try stream.addStreamOutput(sink, type: .audio, sampleHandlerQueue: sink.callbacks)
            try stream.addStreamOutput(sink, type: .microphone, sampleHandlerQueue: sink.callbacks)
            guard let clock = stream.synchronizationClock else { throw Failure("Capture synchronization clock unavailable.") }
            sink.clock = clock
            sink.origin = CMClockGetTime(clock)
            try await stream.startCapture()
            running = true
            print("Recording to \(session.directory.path)\nPress Control-C to finish.")
            while !stop.requested {
                try await Task.sleep(nanoseconds: 100_000_000)
                try sink.worker.sync {
                    if let error = sink.failure { throw error }
                    guard try routes() == route else { throw Failure("Audio route changed. Start a new session.") }
                    let frame = try sink.position(CMClockGetTime(clock))
                    try sink.flush(to: max(0, frame - rate)) // one second of callback jitter allowance
                }
            }
            let end = try sink.position(CMClockGetTime(clock))
            try await stream.stopCapture()
            running = false
            sink.callbacks.sync {}
            try sink.worker.sync {
                if let error = sink.failure { throw error }
                try sink.flush(to: end)
                guard Source.allCases.allSatisfy({ sink.timeline.health[$0]?.packets ?? 0 > 0 }) else {
                    throw Failure("A source supplied no audio packets. Check permissions and play system audio during the test.")
                }
                try session.close()
                try session.report("complete", timeline: sink.timeline)
            }
            print("Saved \(session.frames) frames per track.")
        } catch {
            if running { try? await stream.stopCapture() }
            sink.callbacks.sync {}
            sink.worker.sync {
                try? session.close()
                try? session.report("incomplete", timeline: sink.timeline, reason: error.localizedDescription)
            }
            throw Failure("\(error.localizedDescription) Session: \(session.directory.path)")
        }
    }
}
