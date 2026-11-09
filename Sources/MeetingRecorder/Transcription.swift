import Foundation

enum Transcription {
    static func run(session: URL, enabled: Bool, project: URL? = nil, model: String? = nil) throws {
        guard enabled else { return }
        var arguments = ["transcribe", session.path]
        if let model { arguments += ["--model", model] }
        print("Recording saved. Starting local transcription…")
        do { try execute(arguments: arguments, project: project) }
        catch { throw Failure("Audio saved at \(session.path). \(error.localizedDescription)") }
    }

    static func execute(arguments: [String], project: URL? = nil) throws {
        let root = try project ?? projectDirectory()
        let python = root.appendingPathComponent(".venv/bin/python")
        let script = root.appendingPathComponent("transcribe.py")
        guard FileManager.default.isExecutableFile(atPath: python.path),
              FileManager.default.fileExists(atPath: script.path) else {
            throw Failure("Python environment unavailable. Follow the installation instructions in README.md.")
        }
        fflush(stdout)
        let process = Process()
        process.executableURL = python
        process.arguments = [script.path] + arguments
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.standardOutput
        process.standardError = FileHandle.standardError
        try process.run()
        process.waitUntilExit()
        guard process.terminationReason == .exit, process.terminationStatus == 0 else {
            throw Failure("Transcription/model command did not complete; see the message above.")
        }
    }

    static func projectDirectory() throws -> URL {
        let executable = Bundle.main.executableURL ?? URL(fileURLWithPath: CommandLine.arguments[0])
        var directory = executable.resolvingSymlinksInPath().deletingLastPathComponent()
        while directory.path != "/" {
            if FileManager.default.fileExists(atPath: directory.appendingPathComponent("transcribe.py").path) {
                return directory
            }
            directory.deleteLastPathComponent()
        }
        throw Failure("Recording saved. Cannot locate transcribe.py beside this checkout. Run transcription manually.")
    }
}
