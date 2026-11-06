// swift-tools-version: 5.10
import PackageDescription
import Foundation

let infoPlist = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .appendingPathComponent("Resources/Info.plist").path

let package = Package(
    name: "MeetingTranscriber",
    platforms: [.macOS("15.0")],
    products: [.executable(name: "meeting-recorder", targets: ["MeetingRecorder"])],
    targets: [.executableTarget(name: "MeetingRecorder", linkerSettings: [
        .unsafeFlags(["-Xlinker", "-sectcreate", "-Xlinker", "__TEXT", "-Xlinker", "__info_plist", "-Xlinker", infoPlist])
    ])]
)
