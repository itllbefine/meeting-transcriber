import Foundation

struct RecordingOptions {
    let model: String?
    let meters: Bool
    let automaticTranscription: Bool
    let outputDirectory: String?

    init(_ arguments: [String]) throws {
        var args = arguments
        if args.first == "record" { args.removeFirst() }
        if let index = args.firstIndex(of: "--model") {
            guard index + 1 < args.count, ["small", "medium", "large-v3"].contains(args[index + 1]) else {
                throw Failure("--model requires small, medium or large-v3.")
            }
            model = args[index + 1]
            args.removeSubrange(index...index + 1)
        } else {
            model = nil
        }
        meters = args.contains("--meters")
        automaticTranscription = !args.contains("--no-transcribe")
        args.removeAll { $0 == "--meters" || $0 == "--no-transcribe" }
        guard args.count <= 1, !args.contains(where: { $0.hasPrefix("--") }) else {
            throw Failure("Use meeting-recorder --help.")
        }
        outputDirectory = args.first
    }
}
