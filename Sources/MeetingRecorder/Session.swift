import AVFoundation
import Foundation
import Darwin

// CAF allows a final audio-data chunk with unknown size (-1), so even a killed
// process leaves playable whole PCM frames without a header repair utility.
final class Session {
    let directory: URL
    private var files = [FileHandle]()
    let names = ["mic.caf", "system.caf", "mix.caf"]
    private let started: Date
    var formats = [String: [String: Double]]()
    var routes = [String: String]()
    private(set) var frames = 0

    init(parent: URL, started: Date = Date()) throws {
        self.started = started
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.calendar = Calendar(identifier: .gregorian)
        formatter.timeZone = .current
        formatter.dateFormat = "yyyy-MM-dd_HH-mm-ss"
        let name = "meeting-" + formatter.string(from: started)
        try FileManager.default.createDirectory(at: parent, withIntermediateDirectories: true)
        var candidate = parent.appendingPathComponent(name)
        var suffix = 2
        // mkdir reserves the directory atomically, including concurrent starts.
        while candidate.withUnsafeFileSystemRepresentation({ mkdir($0!, 0o700) }) != 0 {
            guard errno == EEXIST else { throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO) }
            candidate = parent.appendingPathComponent(name + "-\(suffix)")
            suffix += 1
        }
        directory = candidate
        try report("incomplete", timeline: Timeline())
        var header = Data()
        func tag(_ text: String) { header.append(contentsOf: text.utf8) }
        func integer<T: FixedWidthInteger>(_ value: T) {
            var be = value.bigEndian
            withUnsafeBytes(of: &be) { header.append(contentsOf: $0) }
        }
        tag("caff"); integer(UInt16(1)); integer(UInt16(0))
        tag("desc"); integer(Int64(32)); integer(Double(rate).bitPattern)
        tag("lpcm"); integer(UInt32(3)) // float, little endian
        integer(UInt32(8)); integer(UInt32(1)); integer(UInt32(2)); integer(UInt32(32))
        tag("data"); integer(Int64(-1)); integer(UInt32(0))
        for name in names {
            let url = directory.appendingPathComponent(name)
            try header.write(to: url)
            let handle = try FileHandle(forWritingTo: url)
            try handle.seekToEnd()
            files.append(handle)
        }
    }

    func write(_ tracks: [[Float]]) throws {
        for (file, track) in zip(files, tracks) {
            try track.withUnsafeBytes { try file.write(contentsOf: Data($0)) }
        }
        frames += tracks[0].count / 2
    }

    func close() throws {
        for file in files { try file.synchronize(); try file.close() }
    }

    func report(_ state: String, timeline: Timeline, reason: String? = nil) throws {
        struct Manifest: Encodable {
            let version = 1
            let sampleRate = rate
            let state: String, started: Date, framesWrittenPerTrack: Int
            let files: [String], sources: [String: Health], formats: [String: [String: Double]]
            let routes: [String: String], reason: String?
        }
        let sources = Dictionary(uniqueKeysWithValues: timeline.health.map { ($0.key.rawValue, $0.value) })
        let manifest = Manifest(state: state, started: started, framesWrittenPerTrack: frames,
                                files: names, sources: sources, formats: formats, routes: routes, reason: reason)
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        try encoder.encode(manifest).write(to: directory.appendingPathComponent("session.json"), options: .atomic)
    }
}
