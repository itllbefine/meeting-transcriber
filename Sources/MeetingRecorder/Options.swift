import Foundation

struct RecordingOptions {
    let meters: Bool
    let automaticTranscription: Bool
    let outputDirectory: String?

    init(_ arguments: [String]) throws {
        var args = arguments
        if args.first == "record" { args.removeFirst() }
        meters = args.contains("--meters")
        automaticTranscription = !args.contains("--no-transcribe")
        args.removeAll { $0 == "--meters" || $0 == "--no-transcribe" }
        guard args.count <= 1, !args.contains(where: { $0.hasPrefix("--") }) else {
            throw Failure("Use meeting-recorder --help.")
        }
        outputDirectory = args.first
    }
}
