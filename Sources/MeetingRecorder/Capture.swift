import AVFoundation
import CoreAudio
import ScreenCaptureKit

func defaultRoute(_ selector: AudioObjectPropertySelector) throws -> AudioDeviceID {
    var address = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
                                             mElement: kAudioObjectPropertyElementMain)
    var device = AudioDeviceID(0), size = UInt32(MemoryLayout<AudioDeviceID>.size)
    guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &device) == noErr,
          device != 0 else { throw Failure("Default input or output unavailable. Check Sound settings.") }
    return device
}

func routes() throws -> [String: String] {
    try ["input": String(defaultRoute(kAudioHardwarePropertyDefaultInputDevice)),
         "output": String(defaultRoute(kAudioHardwarePropertyDefaultOutputDevice))]
}

final class Capture: NSObject, SCStreamOutput, SCStreamDelegate {
    let worker = DispatchQueue(label: "meeting.writer")
    let callbacks = DispatchQueue(label: "meeting.capture")
    private let slots = DispatchSemaphore(value: 96)
    let session: Session
    var clock: CMClock = CMClockGetHostTimeClock()
    var origin = CMTime.zero
    var timeline = Timeline()
    var failure: Error?
    var levels: [Source: Level] = [:]
    var mixLevel = Level()
    private var lastReport = 0

    init(_ session: Session) { self.session = session }

    func position(_ time: CMTime) throws -> Int {
        let seconds = CMTimeSubtract(time, origin).seconds
        guard seconds.isFinite, abs(seconds) < 86400 else { throw Failure("Unexpected capture clock timestamp.") }
        return Int((seconds * Double(rate)).rounded())
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        worker.async { self.failure = self.failure ?? error }
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .microphone || type == .audio else { return }
        guard slots.wait(timeout: .now()) == .success else {
            // Wait only on failure, bounding outstanding work even on disk stalls.
            worker.sync { self.failure = self.failure ?? Failure("Capture writer queue overflow.") }
            return
        }
        worker.async {
            defer { self.slots.signal() }
            guard self.failure == nil else { return }
            do { try self.consume(buffer, source: type == .microphone ? .mic : .system) }
            catch { self.failure = error }
        }
    }

    func consume(_ sample: CMSampleBuffer, source: Source) throws {
        guard sample.numSamples > 0 else { return }
        guard let desc = sample.formatDescription else { throw Failure("Missing audio format.") }
        let format = AVAudioFormat(cmAudioFormatDescription: desc)
        guard
              [1, 2].contains(format.channelCount), format.sampleRate > 0,
              let pcm = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(sample.numSamples))
        else { throw Failure("Unsupported microphone or system audio format. Use a mono or stereo device.") }
        let formatInfo = ["sampleRate": format.sampleRate, "channels": Double(format.channelCount)]
        if let old = session.formats[source.rawValue], old != formatInfo { throw Failure("Audio format changed mid-session.") }
        session.formats[source.rawValue] = formatInfo
        pcm.frameLength = pcm.frameCapacity
        guard CMSampleBufferCopyPCMDataIntoAudioBufferList(sample, at: 0, frameCount: Int32(sample.numSamples),
                                                           into: pcm.mutableAudioBufferList) == noErr
        else { throw Failure("Could not copy audio samples.") }
        let start = try position(sample.presentationTimeStamp)
        let now = try position(CMClockGetTime(clock))
        guard abs(now - start) <= rate * 4 else { throw Failure("Audio timestamp outside capture clock window.") }
        // The converter maps each source's native PCM format to stereo Float32.
        let output = AVAudioFormat(standardFormatWithSampleRate: Double(rate), channels: 2)!
        if converters[source] == nil {
            guard let converter = AVAudioConverter(from: format, to: output) else { throw Failure("Unsupported PCM conversion.") }
            converter.primeMethod = .none
            if format.channelCount == 1 { converter.channelMap = [0, 0] }
            converters[source] = converter
        }
        let converter = converters[source]!
        guard converter.inputFormat == format else { throw Failure("Source PCM format changed.") }
        let capacity = AVAudioFrameCount(ceil(Double(sample.numSamples) * Double(rate) / format.sampleRate)) + 64
        let converted = AVAudioPCMBuffer(pcmFormat: output, frameCapacity: capacity)!
        var supplied = false, error: NSError?
        let status = converter.convert(to: converted, error: &error) { _, state in
            if supplied { state.pointee = .noDataNow; return nil }
            supplied = true
            state.pointee = .haveData
            return pcm
        }
        if status == .error { throw error ?? Failure("PCM conversion failed.") as NSError }
        let channels = converted.floatChannelData!
        var stereo = [Float]()
        stereo.reserveCapacity(Int(converted.frameLength) * 2)
        for i in 0..<Int(converted.frameLength) { stereo.append(channels[0][i]); stereo.append(channels[1][i]) }
        try timeline.append(Packet(start: start, stereo: stereo), from: source)
        levels[source, default: Level()].observe(stereo, frame: start + stereo.count / 2)
    }

    private var converters: [Source: AVAudioConverter] = [:]

    func flush(to end: Int) throws {
        while timeline.cursor < end {
            let tracks = timeline.render(to: min(end, timeline.cursor + 4096))
            try session.write(tracks)
            mixLevel.observe(tracks[2], frame: timeline.cursor)
        }
        if end - lastReport >= rate * 5 {
            try session.report("incomplete", timeline: timeline)
            lastReport = end
        }
    }
}
