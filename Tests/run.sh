#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p .build/checks
swiftc -module-cache-path .build/checks/cache Sources/MeetingRecorder/Timeline.swift Sources/MeetingRecorder/Session.swift Sources/MeetingRecorder/Transcription.swift Sources/MeetingRecorder/Options.swift Sources/MeetingRecorder/Capture.swift Sources/MeetingRecorder/Feedback.swift Tests/RecorderTests/RecordingTests.swift -o .build/checks/recording-tests
.build/checks/recording-tests
swiftc -module-cache-path .build/checks/cache Sources/MeetingRecorder/Timeline.swift Sources/MeetingRecorder/Feedback.swift Tests/TerminalHarness.swift -o .build/checks/terminal-harness
python3 Tests/terminal_input.py
