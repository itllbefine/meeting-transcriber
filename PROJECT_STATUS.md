# Milestone 1 · 2026-11-06

**Implemented.** Terminal recording on macOS 15+ using Swift and ScreenCaptureKit. One Control-C stops both inputs and the live mix. Every session has a local timestamp directory (meeting-YYYY-MM-DD_HH-mm-ss, with -2/-3 suffixes on collisions), 48 kHz stereo Float32 mic/system/mix CAFs and a JSON manifest. Default mono or stereo devices only. Mono is duplicated across stereo channels. The writer aligns packets on the stream clock, allows one second for late deliveries, fills gaps with silence and mixes each source at half gain. The manifest records format, default device IDs, first/last frame and gap/overlap counts. Sessions start incomplete and become complete only after all writers close.

**Run.** From the repository, run `swift build` and then `.build/debug/meeting-recorder record`. Optionally pass an output directory after `record`. Default output is the Git-ignored recordings directory. Grant microphone and screen/system audio permissions to the launching app. Stop using Control-C or the stop command. Successful stops now launch transcription automatically; pass --no-transcribe to record audio only. Use `afplay` with each CAF path to listen. On an abrupt kill, completed PCM writes can be read directly. Up to the last second can still be buffered. An interrupted write can leave different lengths at the tail. The incomplete manifest frame count is checkpointed every five seconds.

**Automated verification.** Built on Apple silicon, macOS 26.6.2 with Swift 6.2.4. Ran `Tests/run.sh` with Command Line Tools alone. Checks cover delayed sources, gaps, overlap, boundaries, late/duplicate packets, 44.1/48 kHz PCM conversion, mix samples, open-ended CAF decoding before finalization, and a write to a closed file. CLI help smoke check passed.

**First hardware capture · 2026-11-07.** User successfully recorded and stopped from Terminal. Session BE4CA826 contains 2,220,904 frames (46.269 seconds) in each file. Both sources contain nonzero audio, with no full-scale clipping. Mix samples match half mic plus half system within Float32 precision. Manifest reports zero internal packet gaps and overlaps. Input was mono 24 kHz, system stereo 48 kHz, converted to stereo 48 kHz. Device IDs 116/110; user reports AirPods and confirms all three tracks sound correct. Initial source data begins at 372 ms (mic) and 68 ms (system), padded with silence. This establishes successful capture and file alignment; acoustic timing and long-run drift still need measurement.

**Remaining hardware verification.** Start with headphones: system-only playback, then mic-only speech, stop, inspect channel isolation and mix. Next run the 30-minute speaker-route click test and record device, OS, offsets and duration as specified in PROJECT_SPEC.md. Check denial, route loss and abrupt exit on real capture. Actual capture timing and privacy denial/relaunch behavior remain unverified. Windows capture hardware validation remains pending.

**Recording feedback · 2026-11-07.** Built and regression-tested. Run `.build/debug/meeting-recorder record --meters` for Mic/System/Mix bars and seconds written. Default output uses plain lines for screen readers. While recording, type a command and Return: `status` (or empty Return) reports capture state and written duration; `mic` or `system` plays five seconds of level tones; `off` ends monitoring; `stop` finishes the recording. Control-C also works. Both sources use the same pitch and cadence mapping. Quiet or absent/stale input gives 330 Hz beeps spaced 1.5 seconds apart; increasing level raises pitch toward 880 Hz and reduces the interval toward 0.25 seconds. The display refresh rate quantizes actual beep intervals. Status text distinguishes quiet buffers from missing buffers. Visual meters show WAITING or NO DATA for absent/stale sources. Mic/system levels reflect arriving buffers; mix levels reflect written audio, about one second behind capture.

**Feedback validation.** Existing recording checks pass, plus checks for silence versus absent/stale buffers, clipping, numeric level calculation, meter saturation and pitch mapping. Build and CLI help passed. AirPods tone behavior, feedback exclusion from the system track, keyboard interaction with animated meters and VoiceOver usability still require real-device checks. Headphones reduce microphone pickup of feedback. Screen-reader speech is a separate process and may enter system capture. No accessibility conformance claim yet.

**Deferred hardware work.** AirPods feedback exclusion and VoiceOver keyboard testing remain pending; the user subsequently authorized transcription. Longer recording and precise synchronization checks remain outstanding and may be deferred during development.

**Meter input fix · 2026-11-07.** User found that meter redraws obscured commands after the first mic check. Meter mode now manages input echo, preserves a visible command prompt through redraws, supports Backspace/Control-U/Control-W, and limits output to terminal width. Plain mode retains native line editing. Pseudo-terminal regression passed repeated commands, slow typing, editing, arrow sequences, resizing, terminal restoration and plain piped input. Recording regression checks and build passed. A fresh hardware/VoiceOver check is still pending.

**Tone refinement.** Unified mic/system pitch ranges at user request and added level-dependent spacing. Regression tests cover low/high boundaries, quiet and missing input, and increasing pitch/decreasing intervals. Build and existing terminal/recording checks passed. Perceptual confirmation on AirPods is pending.

**Session names.** Replaced UUID recording folder names with local system timestamps. Directory creation reserves each name atomically and adds a numeric suffix if occupied. Collision preservation regression, recording/terminal checks and build passed.


## First transcription milestone · 2026-11-07

- Implemented Python CLI using Faster-Whisper 1.2.1, multilingual small, CPU int8, independent source decoding, VAD and word alignment for segment boundaries. Merge preserves source labels and overlapping start/end intervals. JSON and TXT are generated in a new timestamped transcripts subdirectory on every run.
- Models are downloaded explicitly with a recorded repository revision. Inference uses local paths and offline hub mode. Source audio is read-only; result metadata records engine/dependency versions, settings and source hashes. Interrupted/failed runs retain incomplete state. Only completed version-1 recording sessions are accepted, including older UUID folders.
- Local environment/model installed. Build-independent tests passed for overlap, Unicode, timestamp formatting, repeat runs, failure/retry, and preserving source bytes. Actual small-model decoding passed on a reference-speech CAF fixture with the System copy delayed one second, with Python socket connections blocked. A real AirPods session (meeting-2026-11-07_16-52-04) produced five merged segments. Human accuracy review pending.
- PyAV 16.1.0 is pinned because newer PyAV removed an argument used by this Faster-Whisper version. Tested with Python 3.14.3 on Apple silicon. Installation dependency check passed. Models, recordings, results and virtual environment are Git-ignored.
- Initial synthetic speech generation via macOS say returned empty audio in this environment; replaced that fixture with OpenAI Whisper's public tests/jfk.flac. Silence produced an empty transcript. Reference audio remains under ignored work/.
- Deferred: MLX, translation, SRT/CSV and the outstanding Windows/Mac recorder/accessibility hardware checks. Model selection was implemented in the later milestone below.

Run from the repository:

```sh
# Initial setup on a fresh checkout (Python 3.11+)
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python transcribe.py download

# Offline transcription; omit --language to detect each track's language
.venv/bin/python transcribe.py transcribe recordings/meeting-2026-11-07_16-52-04 --language en
# Optional vocabulary context: --prompt "Names and technical vocabulary."
.venv/bin/python Tests/test_transcribe.py
```

Next: user reviews the generated TXT for recognition and timing. Add the remaining exporters in a separate milestone.

**Automatic transcription.** Successful recorder shutdown now launches the local Python transcriber by default, after files close and terminal settings are restored. Pass --no-transcribe to skip it. Incomplete recordings bypass transcription. Launch/inference failures return an error while the completed audio session stays saved. Regression checks passed for suppression, argument paths with spaces and child-process failure. The Swift launcher also completed real-model transcription of the saved speech fixture. A fresh live stop-to-transcript hardware run is pending.

## Packaging and Windows prototype · 2026-11-08

- Implemented optional record subcommand. meeting-recorder starts recording directly; --meters and --no-transcribe remain available. Option, terminal, recording and transcription regression checks pass.
- Installed this Mac's command at /opt/homebrew/bin/meeting-recorder as a regular launcher. Native code, private Python environment and model now live in ~/Library/Application Support/Meeting Transcriber. The configured recordings destination is the existing checkout recordings folder. Verified --help from /private/tmp and actual-model transcription using the installed Python environment and model. A fresh capture may require a new macOS privacy approval for the release executable.
- Added shared per-user Python installer, Mac/Windows source wrappers and README instructions. Versioned installation activates the new launcher after dependency/model provisioning succeeds. Failed-update and quoted-path tests pass. New installations default to Documents/Meeting Recordings. Test packages require Python 3.11+ and a one-time online setup; bundled Python and signed installers remain future release work.
- Windows prototype uses .NET 10 and NAudio.Wasapi 3.3.0 in this repository. Implements default mic and system-loopback capture, QPC timestamp placement, bounded packet queue, stereo 48 kHz CAF originals/live mix, incomplete/complete manifests, basic numeric meters, device listing and automatic Python transcription. Control-C stops. Audible monitoring and interactive commands are pending.
- Windows recorder compiles on macOS. Its platform-independent synthetic mix/offset/silence/file checks pass. Real Windows device capture, permissions, device changes, timing and interruption recovery are unverified. A no-packet system source produces an incomplete session; play system audio during the first test.
- Added GitHub Actions to build Mac and Windows test packages, run core/transcription/installer checks, smoke-test installed launchers and upload artifacts. Both native runner jobs passed in run 42491715741 (commit 6c241cc): Mac ARM64 and Windows x64 builds, synthetic recorder checks, transcription/installer tests and installed-command smoke checks. Downloadable unsigned artifacts are attached to that run. Initial Windows testing caught a locale-dependent UTF-8 read, now fixed. Repository remains private; share access or explicitly choose a distribution approach before inviting external testers.
- Next: download the Windows x64 test artifact from GitHub Actions run 42545816452, install with Python 3.11+, and test Windows mic/system/mix on hardware. Continue to track the deferred Mac long-recording, feedback-exclusion and VoiceOver checks.


## Model selection and media import · 2026-11-08

- Added small/medium/large-v3 catalog, explicit downloads, downloaded-state listing, saved model preference and per-run override. Original small-model layout remains supported. Model downloads use a per-model lock; readiness metadata is written after completion. Preferences use atomic replacement and stay with shared model storage across installed versions.
- Both native launchers forward models/transcribe commands to shared Python before opening capture devices. Recording accepts --model; automatic transcription honors the saved default when omitted.
- Added local audio/video import, all audio streams decoded independently, stereo downmixed as one source by default, explicit --split-channels, source metadata, original hashes and custom output directory. PTS offsets, gaps and negative preroll are mapped to a common container-relative timeline. Temporary mono WAVs are removed after processing; existing recordings use the original session path.
- Automated tests cover stereo/channel splitting at 44.1 kHz, mono import through inference, video with multiple delayed streams and internal gaps, saved defaults/overrides, source preservation, recording options and launcher arguments. Actual medium-model inference passed on an imported two-stream stereo speech fixture with a one-second offset and Python socket connections blocked. Small remains the default; medium was downloaded for testing. Large-v3 is offered but has not been downloaded or run locally. The installed Mac command passed model listing, import help and real medium-model stereo-file transcription from /private/tmp. Mac and Windows package builds, regression tests and installed-command smoke checks passed in GitHub Actions run 42545816452 at commit 7398409.
- Output for imported files defaults to filename.ext.transcripts/timestamp. Diarization remains deferred; labels identify the source stream or channel.

## Optional speaker diarization · 2026-11-09

- Implemented saved-file/session `transcribe --diarize`, optional positive `--speakers` count per source, and explicit `models download community-1`. Community-1 runs locally on CPU, with offline loading and pyannote telemetry disabled. Model revision and engine are recorded. Weights and credentials remain outside Git/packages.
- Word-level attribution splits transcript segments at speaker changes, scopes labels to each source, and marks multiple intersecting candidates uncertain or missing candidates unknown. JSON retains all overlapping speaker intervals and word candidates. No audio separation, cross-source identity matching or automatic diarization after recording.
- Added optional `--with-diarization` installation and separate pinned requirements. Decoder uses existing PyAV/Faster-Whisper audio loading and supplies a tensor, so pyannote's optional TorchCodec file decoder is unused.
- Automated attribution, source scoping, missing words, silence, uncertain overlap, integration/provenance, invalid count, existing import/transcription, installer, native recorder and terminal tests passed locally. Dependency consistency passed on Python 3.14.3/macOS ARM64.
- Actual medium ASR + Community-1 on the user's saved 2026-11-08_20-15-43 mix detected two speakers automatically (12 speaker turns, 25 transcript segments, five ambiguous segments). This confirms inference works; speaker accuracy still needs listening review. No new recording hardware or accessibility validation was performed. Long-session memory/performance and Windows inference remain pending.
- Installed release updated at /opt/homebrew/bin/meeting-recorder with optional dependencies and the downloaded speaker model. Help/model listing passed. Installed Python runtime repeated medium + Community-1 inference with Python socket connections blocked; completed with two speakers. Source recording was retained. Mac/Windows packaging CI passed for commit 5b7f232 (run 42618807823), including optional dependency installation, speaker-runtime imports, regression tests and installed-command smoke checks. Windows real-model inference and capture hardware still need validation.
