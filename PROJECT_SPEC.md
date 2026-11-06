# Interview recorder and transcriber

## Confirmed requirements

- Deliver macOS first and design for Windows. Provide a simple interface, preferably launched from Terminal.
- Produce synchronized microphone, system-output and combined audio tracks. Retain original recordings for retranscription.
- Transcribe isolated sources independently. Merge timestamped segments chronologically with speaker labels and preserve simultaneous speech.
- Support interchangeable local Faster-Whisper and MLX-Whisper engines where compatible, multilingual recognition, optional translation and contextual vocabulary prompts.
- Allow explicit model selection, download and switching. Recording, transcription and TXT, JSON, SRT and CSV export must work offline after installation and model provisioning. No paid API or cloud processing.

## Proposed architecture for review

1. Start with a Terminal-launched Swift capture helper on macOS 15+. Use ScreenCaptureKit microphone and system audio outputs on one stream. Consume audio only and save no video. Prefer this over a virtual audio driver, which would add routing and installation work. Older macOS support would require evaluating a separate microphone path.
2. Use a Python CLI (argparse) for portable session management, postprocessing and engine adapters. Introduce it after the capture proof. Exchange files and a small versioned JSON manifest across the process boundary. Keep audio callbacks and OS permissions inside the helper. Later implement a Windows helper using shared-mode WASAPI capture and render-endpoint loopback. Select a wrapper only if it exposes packet timestamps, device changes and discontinuities.
3. Keep lossless PCM originals in their source formats with timing metadata. Use a common monotonic session origin, actual source formats, sample counts, first-buffer offsets and timestamp anchors across the recording. Validate clock relationships before comparing timestamps. Align silence, record gaps and correct measured rate drift on derived copies. Create the combined mix after stop using aligned PCM and fixed gain with headroom. Two sources and one derived file meet the three-track goal without a third live writer.
4. Decode each aligned source sequentially with one loaded local model. Carry segment times back to the session timeline. Stable-sort by start, source and sequence, retaining independent end times. Default labels are Mic and System. Multiple remote participants share the System label. Headphones reduce duplicated speech caused by acoustic bleed. Individual remote identification would require separate feeds or diarization.
5. Default to Faster-Whisper on CPU. Offer MLX-Whisper on Apple silicon. Catalog entries identify engine-specific weights, revision, required assets, language and translation capabilities. Explicit download or local import provisions complete models including tokenizer assets. Resolve local paths during inference and report missing files. Record engine, model revision, language, task and prompt for each run in a new result directory. Start with Whisper speech-to-English translation on compatible models.
6. Export all formats from the same segment records. Preserve both intervals in JSON, CSV and labeled TXT. Write overlapping labeled cues in SRT and test player behavior because simultaneous cue display varies.

## Proposed milestones and gates

1. **Mac recording proof.** One Mac, built-in mic, fixed output, one local playback app. A Terminal command saves two independently playable lossless sources and timing/health metadata. Use bounded queues with disk I/O off callbacks. Mark sessions incomplete until both tracks close successfully. Checkpoint audio in short independently readable chunks if the writer cannot survive interruption. Defer mix, model installation and transcription.
   - Automated checks with synthetic buffers: delayed start, silence, missing packet, differing sample rates and writer failure. Verify sample counts, offsets and incomplete status.
   - Hardware gate: run a short headphone isolation test (system-only tone then mic-only speech) and a 30-minute run with identifiable playback clicks audible to the mic at start, middle and end on a fixed wired or speaker route. Compare click positions after mapping both files to session time. Proposed limits: absolute offset at most 50 ms and change from initial offset at most 20 ms, zero unexplained gaps or dropped buffers. Inspect both files and record device, OS, duration and measured results. File duration alone cannot prove sync.
   - Exercise clean stop, denied permission, forced termination and route loss. Denial must give actionable feedback. On interruption retain completed audio and identify partial sessions. Stop explicitly on route loss. Test with the same launch identity intended for users.
2. **Alignment and mix.** Produce three equal-duration aligned deliverables from retained originals. Verify known offsets, silence, drift, stereo handling and peak headroom on synthetic signals and replay the hardware fixture.
3. **One offline ASR path.** Run a locally provisioned Faster-Whisper model on two short overlapping speech fixtures. Verify labels, ordering, overlap retention and a second run with original audio intact.
4. **Transcript exports.** Check four formats against one fixture with overlap, Unicode, quotes and multiline text. Parse JSON/CSV and inspect SRT playback.
5. **Model management and second engine.** Test interrupted download, local import, model switch, offline retry, language, prompt and translation settings. Exercise MLX on Apple silicon. Report unsupported engine/model combinations before decoding.
6. **Windows capture.** Reuse the session contract and portable pipeline. Repeat recording gates on Windows including idle loopback, default-device changes and unplug. Before release on either OS, test sleep, disk exhaustion, Bluetooth format changes and an interview-length soak on supported routes.

## Risks to resolve in testing

- macOS privacy grants and app identity may require a minimally bundled helper. Confirm system audio from the intended call app, including silence periods. Protected content may be unavailable. On Windows loopback follows the chosen render endpoint.
- A single stream does not prove sample alignment. Hardware latency, independent oscillators, resampling and Bluetooth route changes can shift tracks. Log format changes, discontinuities, queue overflow and stop reasons. Never silently compress gaps.
- Long sessions can exceed classic WAV size limits. Choose bounded chunks or a long-file container before long-run support. Keep durable originals when mix or inference fails.
- Establish disk throughput and headroom under load. Delay transcription until recording closes so inference cannot starve capture.

## Upstream references

[Apple capture API walkthrough](https://developer.apple.com/videos/play/wwdc2024/10088/) · [Apple capture sample](https://developer.apple.com/documentation/screencapturekit/capturing-screen-content-in-macos) · [Windows loopback](https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording) · [WASAPI packet timing and flags](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudiocaptureclient-getbuffer) · [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) · [MLX-Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) · [Whisper translation and models](https://github.com/openai/whisper)
