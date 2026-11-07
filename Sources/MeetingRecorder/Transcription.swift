import Foundation

enum Transcription {
    static func run(session: URL, enabled: Bool, project: URL? = nil) throws {
        guard enabled else { return }
        let root = try project ?? projectDirectory()
        let python = root.appendingPathComponent(".venv/bin/python")
        let script = root.appendingPathComponent("transcribe.py")
        guard FileManager.default.isExecutableFile(atPath: python.path),
              FileManager.default.fileExists(atPath: script.path) else {
            throw Failure("Audio saved at \(session.path). Transcription needs the Python environment; follow the setup in PROJECT_STATUS.md.")
        }
        print("Recording saved. Starting local transcription…")
        fflush(stdout)
        let process = Process()
        process.executableURL = python
        process.arguments = [script.path, "transcribe", session.path]
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.standardOutput
        process.standardError = FileHandle.standardError
        do { try process.run() }
        catch { throw Failure("Audio saved at \(session.path). Could not launch transcription: \(error.localizedDescription)") }
        process.waitUntilExit()
        guard process.terminationReason == .exit, process.terminationStatus == 0 else {
            throw Failure("Audio saved at \(session.path). Transcription did not complete. Retry using transcribe.py transcribe with this session path.")
        }
    }

    private static func projectDirectory() throws -> URL {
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
