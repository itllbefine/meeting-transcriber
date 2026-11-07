import Foundation

@main struct TerminalHarness {
    static func main() throws {
        let commands = Commands()
        try commands.start(visual: CommandLine.arguments.contains("--meters"))
        defer { commands.restore() }
        print("READY")
        fflush(stdout)
        while true {
            for command in commands.take() {
                print("\r\u{001B}[2KACCEPTED " + command)
                fflush(stdout)
                if command == "stop" { return }
            }
            if CommandLine.arguments.contains("--meters") {
                commands.render("12s saved | Mic [####--------] | Sys [######------] | Mix [####--------]")
            }
            Thread.sleep(forTimeInterval: 0.02)
        }
    }
}
