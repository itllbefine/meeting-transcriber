#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p .build/checks
swiftc -module-cache-path .build/checks/cache Sources/MeetingRecorder/Timeline.swift Sources/MeetingRecorder/Session.swift Sources/MeetingRecorder/Capture.swift Sources/MeetingRecorder/Feedback.swift Tests/RecorderTests/RecordingTests.swift -o .build/checks/recording-tests
.build/checks/recording-tests
