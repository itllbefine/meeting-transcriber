import Foundation

let rate = 48_000
enum Source: String, CaseIterable, Codable { case mic, system }
struct Failure: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

struct Packet {
    let start: Int
    let stereo: [Float]
    var end: Int { start + stereo.count / 2 }
}

struct Health: Codable {
    var packets = 0
    var firstFrame: Int?
    var lastFrame: Int?
    var missingFramesBetweenPackets = 0
    var overlappingFrames = 0
    var inputHz: Double?
    var inputChannels: Int?
}

// All positions are stereo frames relative to the same capture clock origin.
struct Timeline {
    private(set) var cursor = 0
    private var pending: [Source: [Packet]] = [:]
    private(set) var health: [Source: Health] = [:]

    mutating func append(_ packet: Packet, from source: Source) throws {
        guard packet.end > 0 else { return }
        guard packet.start >= cursor || cursor == 0 else {
            throw Failure("Late \(source.rawValue) packet exceeds the capture buffer at frame \(cursor).")
        }
        var h = health[source] ?? Health()
        var skip = max(0, -packet.start)
        if let last = h.lastFrame {
            h.missingFramesBetweenPackets += max(0, packet.start - last)
            h.overlappingFrames += max(0, last - packet.start)
            skip = max(skip, last - packet.start)
        }
        h.packets += 1
        h.firstFrame = h.firstFrame ?? packet.start
        h.lastFrame = max(h.lastFrame ?? packet.end, packet.end)
        health[source] = h
        if skip < packet.stereo.count / 2 {
            let trimmed = skip == 0 ? packet : Packet(start: packet.start + skip, stereo: Array(packet.stereo.dropFirst(skip * 2)))
            pending[source, default: []].append(trimmed)
        }
    }

    mutating func render(to end: Int) -> [[Float]] {
        precondition(end >= cursor)
        var tracks = [[Float]]()
        for source in Source.allCases {
            var samples = [Float](repeating: 0, count: (end - cursor) * 2)
            for packet in pending[source] ?? [] {
                let first = max(cursor, packet.start)
                let last = min(end, packet.end)
                if last <= first { continue }
                let slice = packet.stereo[(first-packet.start)*2..<(last-packet.start)*2]
                samples.replaceSubrange((first-cursor)*2..<(last-cursor)*2, with: slice)
            }
            pending[source]?.removeAll { $0.end <= end }
            tracks.append(samples)
        }
        tracks.append(zip(tracks[0], tracks[1]).map { 0.5 * $0 + 0.5 * $1 })
        cursor = end
        return tracks
    }
}
