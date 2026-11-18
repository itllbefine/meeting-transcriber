# Meeting Transcriber

Local microphone, system-audio and live-mix recording with offline transcription.
macOS 15+ is the initial platform. Windows x64 capture is experimental and needs
real-device validation. Both live in this repository and use the same CAF session
files and Python transcription/export code.

## Windows setup executable

Download the [verified Windows setup package](https://github.com/itllbefine/meeting-transcriber/actions/runs/44368887140/artifacts/14459750694) (about 851 MB; requires repository access).
The **Build Windows installer** workflow produces
`Meeting-Transcriber-Windows-x64-Setup.exe`. Download its artifact, extract the
ZIP, and double-click the setup executable. This is an unsigned test installer
for Windows x64. It installs for the current user without administrator access.

It includes a private Python runtime, dependencies, the small Whisper model and
Community-1 speaker detection. No Python installation, Hugging Face account or
network connection is needed during setup or first use. Downloading larger
Whisper models later requires internet.

Open a new PowerShell window after setup and run `meeting-recorder --meters`.
A **Meeting Transcriber Terminal** Start-menu shortcut also opens command help.
Recordings go to Documents/Meeting Recordings. Uninstall through Windows Settings;
recordings, downloaded models and model preferences are retained. The installer
removes its own PATH entry and leaves other PATH entries intact.

The existing script-based packages below remain available for Mac and developers.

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

## Models and existing recordings

The default model is small. Download larger models explicitly, then either select
a saved default or override it for one run:

```sh
meeting-recorder models list
meeting-recorder models download medium
meeting-recorder models use medium
meeting-recorder --meters
meeting-recorder --meters --model small
meeting-recorder models download large-v3
```

Available models are small, medium and large-v3. Larger models require more memory
and processing time. The saved preference applies to automatic and manual
transcription, and persists across application updates. Downloads require network
access; inference uses downloaded models locally. Downloading a model alone does
not change the selected default.

Transcribe an audio file, a video file, or a completed recording folder:

```sh
meeting-recorder transcribe "/path/to/meeting.mp4"
meeting-recorder transcribe "/path/to/audio.wav" --model medium --language en
meeting-recorder transcribe "/path/to/session-folder"
```

Every audio stream is transcribed independently, then merged by timestamp.
Stereo is one source by default. Explicitly use `--split-channels` only when
channels should be treated as separate sources. Source labels such as Audio 1
and Audio 2 identify streams; add `--diarize` for speaker detection within each source.

For imported files, results go into a timestamped directory inside
`filename.ext.transcripts` beside the input. Use `--output-dir "/path/to/results"`
to choose another parent directory. Recording sessions keep their existing
`transcripts` location. Originals are preserved, and subsequent runs create new
results. Import preserves stream offsets/gaps relative to the container start,
and uses temporary mono audio for inference. Formats/codecs must be supported by
the bundled PyAV decoder.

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

### Optional speaker detection

Current Mac and Windows test packages include Community-1 and its notices.
The normal `install.py --add-path` command installs the speaker runtime and
copies the bundled weights automatically. No Hugging Face account, token or
separate speaker-model download is needed. Python dependencies and the default
Whisper model still require internet during initial setup; inference is offline.

Source-only installations can use `--with-diarization` and the upstream gated
model download, or place the `community-1.zip` release asset beside the installer
resources to use the same bundled flow. Model weights stay outside Git history.

```sh
meeting-recorder transcribe "/path/to/mix.caf" --model medium --language en --diarize
# Optional known count, applied independently to every source:
meeting-recorder transcribe "/path/to/audio.wav" --diarize --speakers 2
```

Inference runs locally on CPU with telemetry disabled and offline model loading.
The initial runtime installation and model download need internet access.
Speaker labels are local to each source and run; they do not identify people or
match speakers between Mic and System. Stereo remains one source by default.
TXT includes speaker labels and uncertain assignments; JSON also retains word
candidates and all overlapping speaker intervals under each source's
`speaker_turns`. Silence outside detected turns is labeled unknown. A word
crossing a speaker boundary can also be marked uncertain. Diarization does not
separate overlapping voices or recover speech Whisper missed. Count and
attribution need human review, especially for short or overlapping recordings.
Automatic post-recording transcription remains unchanged; diarization is opt-in
when retranscribing saved audio. Community-1 is bundled in test packages with attribution and license notices.
Credentials and model weights are never committed to Git. Long recordings use memory for the decoded source waveform.

Windows devices that return unusable capture timestamps use device-frame timing
with a warning that cross-track alignment is estimated. This avoids an immediate
clock-window abort, but synchronization must be checked on that device. Timing
mode and initial clock readings are retained in `session.json`. Device resets,
reported timestamp errors, discontinuities and excessive timing divergence still
stop recording and retain an incomplete session.

Transcript entries use available word timestamps and split at pauses longer than
one second. JSON retains original ASR segment bounds and marks segment-timing
fallbacks when word timestamps are unavailable, invalid, or disagree with the
segment text. This does not correct an erroneous timestamp on an individual word.
