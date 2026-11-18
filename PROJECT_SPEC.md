# Meeting Transcriber

## Confirmed requirements

- Deliver macOS first and design for Windows. Provide an installable meeting-recorder Terminal command. Starting recording is the default action; record is an optional alias. Provide visual recording confirmation and accessible feedback for blind users.
- Produce synchronized microphone, system-output and combined audio tracks. Automatically transcribe after a successful recording stop unless --no-transcribe is passed. Retain original recordings for retranscription. Name new session folders with the local system timestamp, adding a numeric suffix if that name already exists.
- Transcribe isolated sources independently. Merge timestamped segments chronologically with speaker labels and preserve simultaneous speech.
- Accept existing local audio/video files. Treat each audio stream independently and stereo as one source by default; split channels only on explicit request. Preserve stream timing and originals for future diarization.
- Support interchangeable local Faster-Whisper and MLX-Whisper engines where compatible, multilingual recognition, optional translation and contextual vocabulary prompts.
- Allow explicit model selection, download and switching. Recording, transcription and TXT, JSON, SRT and CSV export must work offline after installation and model provisioning. No paid API or cloud processing.

## Architecture

Approved for Milestone 1: Terminal-launched Swift recorder on macOS 15+, ScreenCaptureKit and three live files. The first Faster-Whisper transcription milestone is also approved, with the longer hardware/accessibility gates deferred. Windows capture prototyping and portable per-user installers are authorized. Additional-engine decisions remain proposals.

1. Start with a Terminal-launched Swift capture helper on macOS 15+. Use ScreenCaptureKit microphone and system audio outputs on one stream. Consume audio only and save no video. Prefer this over a virtual audio driver, which would add routing and installation work. Older macOS support would require evaluating a separate microphone path.
2. Use a Python CLI (argparse) for portable session management, postprocessing and engine adapters. Introduce it after the capture proof. Exchange files and a small versioned JSON manifest across the process boundary. Keep audio callbacks and OS permissions inside the helper. Windows prototype uses .NET 10 and NAudio.Wasapi 3.3.0 shared-mode capture and render-endpoint loopback, exposing QPC packet timestamps and discontinuity flags. Both platforms share the CAF session contract and Python transcription.
3. Write three lossless tracks live with one start/stop action. Use capture timestamps and a short buffer to place each source on a common session timeline and mix the same aligned blocks with headroom. Retain source format and timing metadata. Ordinary recording requires no calibration.
4. Decode each aligned source sequentially with one loaded local model. Carry segment times back to the session timeline. Stable-sort by start, source and sequence, retaining independent end times. Default labels are Mic and System. Multiple remote participants share the System label. Headphones reduce duplicated speech caused by acoustic bleed. Keep the source label on each segment. Optional local Community-1 diarization on saved sources is approved. Detect speaker count automatically or accept a known count per source. Attribute Whisper words conservatively, retain overlapping speaker turns in JSON, and flag ambiguous or unknown attribution. Speaker identities remain scoped to each source/run. Producing isolated audio for individual voices remains deferred.
5. Use Faster-Whisper on CPU with small, medium and large-v3 model choices, explicit downloads, a persistent default and per-run overrides. Offer MLX-Whisper on Apple silicon. Catalog entries identify engine-specific weights, revision, required assets, language and translation capabilities. Explicit download or local import provisions complete models including tokenizer assets. Resolve local paths during inference and report missing files. Record engine, model revision, language, task and prompt for each run in a new result directory. Start with Whisper speech-to-English translation on compatible models.
6. Export all formats from the same segment records. Preserve both intervals in JSON, CSV and labeled TXT. Write overlapping labeled cues in SRT and test player behavior because simultaneous cue display varies.

## Recording feedback

- Display labeled Mic, System and Mix level meters, elapsed recorded time and writer status. Use text labels alongside any colors.
- Offer plain text output with stable lines for start, successful save and errors, plus an on-demand keyboard status command. Avoid repeated meter redraws in this mode.
- Implemented initial audible check: mic/system line commands produce five seconds of level-dependent tones in the recorder process. Both sources share a pitch and cadence scale. Quiet or missing input produces low, widely spaced beeps; stronger input produces higher, more frequent beeps. Text status distinguishes silence from missing buffers. Optional start/stop/error sounds and built-in speech remain proposed. Report actual capture and writer progress. Distinguish quiet audio from missing input buffers or failed writes.
- Test the full keyboard flow with VoiceOver in macOS Terminal, then NVDA on Windows. Sound feedback and screen reader speech may enter the system track or bleed into the microphone. Verify routing before promising clean recordings with feedback enabled.
- Initial feedback implementation includes optional meters, plain text status, and on-demand tones. Accessibility validation and feedback routing checks are pending. Reference principle: accessible status updates without moving focus, as described in [W3C status-message guidance](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html). ARIA is web-specific; Terminal behavior requires direct assistive-technology testing.

## Proposed milestones and gates

1. **Mac recording proof.** One Mac, built-in mic, fixed output, one local playback app. A Terminal command saves both lossless sources, their live mix and timing/health metadata. Use bounded queues with disk I/O off callbacks. Mark sessions incomplete until all three tracks close successfully. Checkpoint audio in short independently readable chunks if the writer cannot survive interruption. Defer model installation and transcription.
   - Automated checks with synthetic buffers: delayed start, silence, missing packet, differing sample rates and writer failure. Verify sample counts, offsets and incomplete status.
   - Development-only hardware gate: run a short headphone isolation test (system-only tone then mic-only speech) and a 30-minute run with identifiable playback clicks audible to the mic at start, middle and end on a fixed wired or speaker route. Compare click positions after mapping both files to session time. Proposed limits: absolute offset at most 50 ms and change from initial offset at most 20 ms, zero unexplained gaps or dropped buffers. Inspect all three files and record device, OS, duration and measured results. File duration alone cannot prove sync.
   - Exercise clean stop, denied permission, forced termination and route loss. Denial must give actionable feedback. On interruption retain completed audio and identify partial sessions. Stop explicitly on route loss. Test with the same launch identity intended for users.
2. **Recording regression checks.** Verify matching start, end and duration across all three live files. Verify known offsets, silence, drift, stereo handling and peak headroom on synthetic signals and replay the hardware fixture.
3. **One offline ASR path.** Run a locally provisioned Faster-Whisper model on two short overlapping speech fixtures. Verify labels, ordering, overlap retention and a second run with original audio intact.
4. **Transcript exports.** Check four formats against one fixture with overlap, Unicode, quotes and multiline text. Parse JSON/CSV and inspect SRT playback.
5. **Model management and second engine.** Test interrupted download, local import, model switch, offline retry, language, prompt and translation settings. Exercise MLX on Apple silicon. Report unsupported engine/model combinations before decoding.
6. **Windows capture.** Reuse the session contract and portable pipeline. Repeat recording gates on Windows including idle loopback, default-device changes and unplug. Before release on either OS, test sleep, disk exhaustion, Bluetooth format changes and a meeting-length soak on supported routes.

## Risks to resolve in testing

- macOS privacy grants and app identity may require a minimally bundled helper. Confirm system audio from the intended call app, including silence periods. Protected content may be unavailable. On Windows loopback follows the chosen render endpoint.
- A single stream does not prove sample alignment. Hardware latency, independent oscillators, resampling and Bluetooth route changes can shift tracks. Log format changes, discontinuities, queue overflow and stop reasons. Never silently compress gaps.
- Long sessions can exceed classic WAV size limits. Choose bounded chunks or a long-file container before long-run support. Keep durable originals when mix or inference fails.
- Establish disk throughput and headroom under load. Delay transcription until recording closes so inference cannot starve capture.

## Upstream references

[Apple capture API walkthrough](https://developer.apple.com/videos/play/wwdc2024/10088/) · [Apple capture sample](https://developer.apple.com/documentation/screencapturekit/capturing-screen-content-in-macos) · [Windows loopback](https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording) · [WASAPI packet timing and flags](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer) · [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) · [MLX-Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) · [Whisper translation and models](https://github.com/openai/whisper)

## Bundled speaker model

Authorized: include Community-1 weights and attribution in Mac/Windows packages. Install without Hugging Face authentication; retain weights as a versioned release asset outside Git. Initial Python/Whisper setup still needs internet.

## Windows simple installer

Authorized: per-user unsigned Windows x64 setup executable with embedded Python, dependencies, small Whisper and Community-1. Installation/first use must work offline with no separately installed Python. Add the command to user PATH and preserve recordings/models/preferences on uninstall. Signing and Windows capture hardware validation remain separate.

## Transcript grouping

Approved: use valid word timestamps for exported bounds and split pauses greater than one second in ordinary and diarized transcripts. Retain recognized text and cross-source overlaps. Preserve original segment bounds and mark fallback reasons when word timings are unusable; do not invent shorter boundaries for an overlong individual word.
