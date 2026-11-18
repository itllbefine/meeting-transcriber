# Project instructions

- Read PROJECT_SPEC.md and PROJECT_STATUS.md before work. Milestone 1 is authorized for macOS 15+ using Swift and ScreenCaptureKit. The user authorized the first Faster-Whisper transcription milestone with longer hardware and accessibility checks deferred. Keep those checks listed as pending.
- Treat confirmed product requirements as firm. Keep proposals separate until agreed. Discuss changes affecting functionality, architecture, security, maintainability or scope. Resolve routine implementation details independently.
- Work in small vertical milestones. Prefer established libraries, simple interfaces and OS-native capture. Keep platform details out of shared transcription and export logic.
- Keep recordings and inference local, preserve source audio, and retain timing and overlap throughout processing. Use synthetic fixtures for automated tests. Keep personal recordings, model weights and generated sessions out of Git.
- Use descriptive names, explicit units for times and samples, actionable errors and small focused modules. Exercise normal and failure paths before committing.
- Record implementation state, automated results and dated hardware observations separately. Include device, OS, route, duration and measurements for capture claims.
- Commit coherent verified changes. Preserve working behavior. Update the spec after architecture agreement and the status file after each milestone.

- Windows capture development and reproducible per-user packaging are authorized in this repository. Share transcription and session formats. Distinguish cross-compilation/CI from real Windows hardware validation. Rebuild the installed release binary when changing the Mac command; installed package versions are separate from checkout builds.

- Optional Community-1 diarization of saved files/sessions is authorized. Keep its dependencies optional, disable telemetry before importing pyannote, load models locally, preserve overlap and uncertain attribution, and never commit credentials or model weights. Speaker labels are scoped per source/run.
- Community-1 bundling is authorized. Keep weights out of Git, publish the credential-free checksummed model ZIP as a versioned release asset, and include it in both platform packages. Preserve upstream cards and attribution. Bundled installations must work without Hugging Face authentication.

- Windows self-contained setup is authorized. Keep the existing script installers working. Ship private Python and local models; test actual setup, offline inference without Python on PATH, repair, and uninstall/PATH cleanup in Windows CI. Preserve user recordings/models on uninstall.
- Windows invalid-QPC fallback must retain a fixed device-frame anchor, emit an estimated-alignment warning, and record timing diagnostics. Do not claim hardware synchronization from synthetic tests or silently suppress counter resets/discontinuities.
