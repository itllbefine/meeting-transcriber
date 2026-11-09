import AVFoundation

private func assertEqual<T: Equatable>(_ actual: T, _ expected: T) {
    precondition(actual == expected, "Expected \(expected), got \(actual)")
}

@main struct RecordingTests {
    static func testDelayedSourcesGapAndOverlapInMix() throws {
        var t = Timeline()
        try t.append(Packet(start: 0, stereo: [1,1,1,1]), from: .mic)
        try t.append(Packet(start: 1, stereo: [-1,1]), from: .system)
        try t.append(Packet(start: 3, stereo: [1,1]), from: .mic)
        assertEqual(t.render(to: 2), [[1,1,1,1], [0,0,-1,1], [0.5,0.5,0,1]])
        assertEqual(t.render(to: 4), [[0,0,1,1], [0,0,0,0], [0,0,0.5,0.5]])
        assertEqual(t.health[.mic]?.missingFramesBetweenPackets, 1)
        do { try t.append(Packet(start: 1, stereo: [1,1]), from: .mic); fatalError("accepted late packet") } catch is Failure {}
    }

    static func testPreOriginAndDuplicateFrames() throws {
        var t = Timeline()
        try t.append(Packet(start: -1, stereo: [9,9,1,1]), from: .mic)
        try t.append(Packet(start: 0, stereo: [8,8,2,2]), from: .mic)
        assertEqual(t.render(to: 2)[0], [1,1,2,2])
    }

    static func testUnfinalizedFilesArePlayable() throws {
        let parent = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: parent) }
        let session = try Session(parent: parent)
        try session.write([[0.25,-0.25], [0,0], [0.125,-0.125]])
        for (index, name) in session.names.enumerated() {
            let file = try AVAudioFile(forReading: session.directory.appendingPathComponent(name))
            assertEqual(file.length, 1)
            let buffer = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: 1)!
            try file.read(into: buffer)
            let expected: [Float] = [0.25,0,0.125]
            assertEqual(buffer.floatChannelData![0][0], expected[index])
            assertEqual(buffer.floatChannelData![1][0], -expected[index])
        }
        let manifest = try Data(contentsOf: session.directory.appendingPathComponent("session.json"))
        precondition(String(decoding: manifest, as: UTF8.self).contains("incomplete"))
        try session.close()
    }

    static func testPacketConversionAndWriterFailure() throws {
        let parent = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: parent) }
        let session = try Session(parent: parent)
        let capture = Capture(session)
        capture.origin = CMClockGetTime(capture.clock)
        for (hz, source) in [(44100, Source.mic), (48000, Source.system)] {
            let count = hz / 10
            let format = AVAudioFormat(standardFormatWithSampleRate: Double(hz), channels: 1)!
            var block: CMBlockBuffer?
            assertEqual(CMBlockBufferCreateWithMemoryBlock(allocator: nil, memoryBlock: nil,
                blockLength: count * 4, blockAllocator: nil, customBlockSource: nil,
                offsetToData: 0, dataLength: count * 4, flags: 0, blockBufferOut: &block), noErr)
            let amplitudes = Array(repeating: Float(0.25), count: count)
            amplitudes.withUnsafeBytes { bytes in
                assertEqual(CMBlockBufferReplaceDataBytes(with: bytes.baseAddress!, blockBuffer: block!,
                    offsetIntoDestination: 0, dataLength: bytes.count), noErr)
            }
            var buffer: CMSampleBuffer?
            assertEqual(CMAudioSampleBufferCreateReadyWithPacketDescriptions(allocator: nil,
                dataBuffer: block!, formatDescription: format.formatDescription, sampleCount: count,
                presentationTimeStamp: capture.origin, packetDescriptions: nil, sampleBufferOut: &buffer), noErr)
            try capture.consume(buffer!, source: source)
        }
        let tracks = capture.timeline.render(to: 4800)
        for track in tracks {
            precondition(abs(track[2000] - 0.25) < 0.001 && abs(track[2001] - 0.25) < 0.001)
        }
        try session.write(tracks)
        try session.close()
        do {
            try session.write(tracks)
            fatalError("Expected closed writer to fail")
        } catch { assertEqual(session.frames, 4800) }
    }

    static func testFeedbackStatesAndLevels() {
        var level = Level()
        assertEqual(level.state(at: 0), "waiting for audio buffers")
        level.observe([0, 0], frame: 480)
        assertEqual(level.state(at: 480), "quiet")
        let quiet = level.tone(at: 480)
        assertEqual(quiet.frequency, 330)
        assertEqual(quiet.interval, 1.5)
        level.observe([-0.5, 0.1], frame: 960)
        assertEqual(level.state(at: 960), "audio detected")
        precondition(abs(level.decibels + 6.0206) < 0.001)
        precondition(level.tone(at: 960).frequency > quiet.frequency)
        precondition(level.tone(at: 960).interval < quiet.interval)
        level.observe([1], frame: 1440)
        assertEqual(level.state(at: 1440), "clipping")
        assertEqual(level.bar, "############")
        assertEqual(level.tone(at: 1440).frequency, 880)
        assertEqual(level.tone(at: 1440).interval, 0.25)
        assertEqual(level.tone(at: rate * 3).frequency, quiet.frequency)
        assertEqual(level.tone(at: rate * 3).interval, quiet.interval)
        assertEqual(Level().tone(at: 0).frequency, quiet.frequency)
        assertEqual(Level().tone(at: 0).interval, quiet.interval)
        assertEqual(level.state(at: rate * 3), "no recent audio buffers")
        assertEqual(level.display(at: rate * 3), "  NO DATA   ")
    }

    static func testTimestampCollisionPreservesRecording() throws {
        let parent = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: parent) }
        let start = Date(timeIntervalSince1970: 1794087000)
        let first = try Session(parent: parent, started: start)
        try first.write([[0.25, 0.25], [0, 0], [0.125, 0.125]])
        try first.close()
        let original = try Data(contentsOf: first.directory.appendingPathComponent("mic.caf"))
        let second = try Session(parent: parent, started: start)
        try second.close()
        assertEqual(second.directory.lastPathComponent, first.directory.lastPathComponent + "-2")
        precondition(first.directory.lastPathComponent.range(
            of: #"^meeting-\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$"#,
            options: .regularExpression) != nil)
        assertEqual(try Data(contentsOf: first.directory.appendingPathComponent("mic.caf")), original)
    }

    static func testAutomaticTranscriptionLaunchAndSuppression() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let session = root.appendingPathComponent("session with spaces")
        try Transcription.run(session: session, enabled: false, project: root)
        precondition(!FileManager.default.fileExists(atPath: root.path))
        let bin = root.appendingPathComponent(".venv/bin")
        try FileManager.default.createDirectory(at: bin, withIntermediateDirectories: true)
        let python = bin.appendingPathComponent("python")
        try "#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$0.args\"\n".write(to: python, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: python.path)
        try "".write(to: root.appendingPathComponent("transcribe.py"), atomically: true, encoding: .utf8)
        try Transcription.run(session: session, enabled: true, project: root, model: "medium")
        let arguments = try String(contentsOf: bin.appendingPathComponent("python.args"), encoding: .utf8)
        assertEqual(arguments, root.appendingPathComponent("transcribe.py").path + "\ntranscribe\n" + session.path + "\n--model\nmedium\n")
        try "#!/bin/sh\nexit 7\n".write(to: python, atomically: true, encoding: .utf8)
        do {
            try Transcription.run(session: session, enabled: true, project: root)
            fatalError("Expected transcription failure")
        } catch is Failure {}
    }

    static func testShortCommandOptions() throws {
        let selected = try RecordingOptions(["record", "--model", "medium", "--meters"])
        assertEqual(selected.model, "medium")
        assertEqual(selected.meters, true)
        let defaults = try RecordingOptions([])
        assertEqual(defaults.automaticTranscription, true)
        assertEqual(defaults.meters, false)
        assertEqual(defaults.outputDirectory, nil)
        for arguments in [["--meters", "--no-transcribe", "/tmp/meeting audio"],
                          ["record", "--meters", "--no-transcribe", "/tmp/meeting audio"]] {
            let options = try RecordingOptions(arguments)
            assertEqual(options.meters, true)
            assertEqual(options.automaticTranscription, false)
            assertEqual(options.outputDirectory, "/tmp/meeting audio")
        }
        do {
            _ = try RecordingOptions(["--typo"])
            fatalError("Unknown flag accepted")
        } catch is Failure {}
    }

    static func main() throws {
        try testShortCommandOptions()
        try testAutomaticTranscriptionLaunchAndSuppression()
        try testTimestampCollisionPreservesRecording()
        testFeedbackStatesAndLevels()
        try testDelayedSourcesGapAndOverlapInMix()
        try testPreOriginAndDuplicateFrames()
        try testUnfinalizedFilesArePlayable()
        try testPacketConversionAndWriterFailure()
        print("Recording checks passed.")
    }
}
