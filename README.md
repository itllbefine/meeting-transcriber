# Meeting Transcriber

Local microphone, system-audio and live-mix recording with offline transcription.
macOS 15+ is the initial platform. Windows x64 capture is experimental and needs
real-device validation. Both live in this repository and use the same CAF session
files and Python transcription/export code.

## Install a test package

Download the Apple-silicon Mac or Windows x64 package from the **Build test packages** GitHub
Actions run, then extract it. Intel Mac packages have not been built in CI yet. These are unsigned test builds. Install Python
3.11 or newer first (Python 3.12 is tested in CI). The installer creates a private
Python environment and downloads the multilingual small model, about 465 MB.
No Python packages are installed globally. Network access is needed for initial
setup; recording and transcription subsequently run locally.

From the extracted package folder on macOS:

```sh
python3 install.py --add-path
```

On Windows, from PowerShell:

```powershell
py -3 install.py --add-path
```

Open a new terminal window. Start with:

```sh
meeting-recorder --meters
```

The `record` word is optional. Control-C finishes recording and starts
transcription automatically. Add `--no-transcribe` for audio-only recording.
New installations save sessions in **Documents/Meeting Recordings**. To choose
another destination, append its path, in quotes if it contains spaces.

On macOS, type `status`, `mic`, `system`, `off` or `stop`, then Return.
Mic/system play five-second level tones; use headphones. Default plain text
output supports screen-reader testing. VoiceOver validation is still pending.

On Windows, the initial controls are Control-C, numeric meters and
`--list-devices`. Audible monitoring and interactive commands are pending.
Use the default microphone/output devices, play some system audio and speak,
then stop. Inspect mic.caf, system.caf, mix.caf and session.json. Route changes
and reported capture errors end the session with incomplete status. Privacy
settings must allow desktop apps to use the microphone.

Each successful transcription adds a timestamped subfolder under
`transcripts/`, containing TXT, JSON and completion/settings metadata.
Both sources retain independent timestamps, including overlapping speech.

## Build and install from source

Mac developers need Xcode Command Line Tools and Python 3.11+:

```sh
./install.sh --add-path
```

Windows developers need the .NET 10 SDK and Python 3.11+:

```powershell
.\windows\install.ps1
```

Installations use per-user application data and a small command launcher.
Versioned runtime folders allow setup to finish before replacing the active
launcher. Models are shared across versions. Keep old versions while a recording
is running. The source checkout is unnecessary for an installed test package.
The installer supports `--prefix`, `--bin-dir`, `--recordings-dir`, and
`--skip-model`; use `--help` for details. With `--skip-model`, use
`--no-transcribe` until provisioning a model.

For development directly in the checkout, see PROJECT_STATUS.md for
Python setup and transcription commands. Run `Tests/run.sh` on macOS,
`python Tests/test_transcribe.py` in the transcription environment,
and `dotnet run --project windows/MeetingRecorder -- --self-test` for
the Windows recorder's platform-independent file/timeline checks.

## Distribution roadmap and limitations

GitHub Actions builds platform-specific test packages and runs synthetic tests.
Hardware capture, privacy prompts and assistive technology require separate tests.
The repository is private, so testers need access to download its artifacts.
A public release would need an explicit visibility/distribution decision.

Current test packages require Python. A later end-user release should bundle its
Python runtime and dependencies, provide signed/notarized Mac packages and a
signed Windows installer, and offer model provisioning during setup. These
release-signing and runtime-bundling steps are pending.

Windows capture uses .NET 10 and NAudio.Wasapi 3.3.0 (MIT), with native WASAPI
packet timestamps. Automatic transcription uses Faster-Whisper and separately
downloaded model weights. Native dependencies retain their upstream licenses.
