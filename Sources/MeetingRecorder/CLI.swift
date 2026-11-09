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
            if let command = args.first, ["models", "transcribe"].contains(command) {
                try Transcription.execute(arguments: args)
                return
            }
            if args.contains("--help") {
                print("Usage: meeting-recorder [record] [--meters] [--no-transcribe] [--model NAME] [output-directory]\nOther commands: models list, models download NAME, models use NAME, transcribe FILE [--model NAME] [--split-channels].\nStarts recording immediately. Press Control-C to finish. Plain text is the default.\nRecordings go to the installed recordings folder, or this checkout's recordings directory when run from source.\nTranscription runs automatically after a successful stop; --no-transcribe skips it.\nDuring recording, type status, mic, system, off, or stop and press Return.")
                return
            }
            let options = try RecordingOptions(args)
            let parent: URL
            if let path = options.outputDirectory {
                parent = URL(fileURLWithPath: path)
            } else if let path = ProcessInfo.processInfo.environment["MEETING_RECORDER_RECORDINGS"] {
                parent = URL(fileURLWithPath: path)
            } else {
                parent = try Transcription.projectDirectory().appendingPathComponent("recordings")
            }
            let session = try await record(parent: parent, meters: options.meters)
            try Transcription.run(session: session, enabled: options.automaticTranscription, model: options.model)
        } catch {
            FileHandle.standardError.write(Data("Error: \(error.localizedDescription)\n".utf8))
            exit(1)
        }
    }

    static func record(parent: URL, meters: Bool) async throws -> URL {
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
            let previous = signal(number, SIG_IGN)
            let source = DispatchSource.makeSignalSource(signal: number, queue: .global())
            source.setEventHandler { stop.stop() }
            source.resume()
            return (source, number, previous)
        }
        defer {
            for (source, number, previous) in signals {
                source.cancel()
                signal(number, previous)
            }
        }
        let commands = Commands()
        let visual = meters && isatty(STDOUT_FILENO) == 1 && isatty(STDIN_FILENO) == 1
        var tone: LevelTone?
        var monitored: Source?
        var monitorUntil = Date.distantPast
        var lastDisplay = Date.distantPast
        defer {
            commands.restore()
            tone?.stop()
            if visual { print("") }
        }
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
            print("Type status, mic, system, off, or stop, then Return. Mic/system play five seconds of level tones; use headphones. Both sources use the same tones: stronger audio gives higher, faster beeps. Feedback may be audible in the microphone.")
            try commands.start(visual: visual)
            while !stop.requested {
                try await Task.sleep(nanoseconds: 100_000_000)
                let snapshot = try sink.worker.sync { () -> (Int, [Source: Level], Level, Int) in
                    if let error = sink.failure { throw error }
                    guard try routes() == route else { throw Failure("Audio route changed. Start a new session.") }
                    let frame = try sink.position(CMClockGetTime(clock))
                    try sink.flush(to: max(0, frame - rate)) // one second of callback jitter allowance
                    let result = (frame, sink.levels, sink.mixLevel, session.frames)
                    if Date().timeIntervalSince(lastDisplay) >= 0.25 {
                        for source in Source.allCases { sink.levels[source]?.peak = 0 }
                        sink.mixLevel.peak = 0
                    }
                    return result
                }
                let (frame, levels, mix, written) = snapshot
                for command in commands.take() {
                    if visual { print("\r\u{001B}[2K", terminator: "") }
                    switch command {
                    case "status", "":
                        print("Recording. \(written / rate) seconds written. Mic: \((levels[.mic] ?? Level()).state(at: frame)). System: \((levels[.system] ?? Level()).state(at: frame)). Mix peak \(Int(mix.decibels)) dBFS.")
                    case "mic", "system":
                        tone?.stop()
                        do {
                            tone = try LevelTone()
                            monitored = Source(rawValue: command)
                            monitorUntil = Date().addingTimeInterval(5)
                            print("\(command) monitoring for five seconds. Quiet or missing input gives low, slow beeps. Stronger audio gives higher, faster beeps. Use status to check buffer delivery.")
                        } catch { tone = nil; monitored = nil; print("Monitoring unavailable: \(error.localizedDescription)") }
                    case "off":
                        tone?.stop(); tone = nil; monitored = nil
                        print("Audio monitoring off.")
                    case "stop": stop.stop()
                    default: print("Commands: status, mic, system, off, stop. Press Return after the command.")
                    }
                }
                if Date() >= monitorUntil, tone != nil {
                    tone?.stop(); tone = nil; monitored = nil
                    if visual { print("") }
                    print("Audio monitoring finished.")
                }
                if Date().timeIntervalSince(lastDisplay) >= 0.25 {
                    let mic = levels[.mic] ?? Level(), system = levels[.system] ?? Level()
                    if visual {
                        commands.render("\(written / rate)s saved | Mic [\(mic.display(at: frame))] | Sys [\(system.display(at: frame))] | Mix [\(mix.display(at: frame))]")
                    }
                    if let source = monitored { tone?.pulse(level: levels[source] ?? Level(), frame: frame) }
                    lastDisplay = Date()
                }
            }
            tone?.stop(); tone = nil
            if visual { print("") }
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
            return session.directory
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
