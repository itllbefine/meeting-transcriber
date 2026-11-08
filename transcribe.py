#!/usr/bin/env python3
"""Local transcription of completed Meeting Transcriber sessions."""
import argparse
from datetime import datetime
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
MODEL_ROOT = Path(os.environ.get("MEETING_RECORDER_MODEL_DIR", str(ROOT / "models")))
MODEL = MODEL_ROOT / "small"
os.environ.setdefault("HF_HOME", str(MODEL_ROOT / ".hub"))


def save_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def download():
    from huggingface_hub import HfApi, snapshot_download
    repository = "Systran/faster-whisper-small"
    info_file = MODEL / "model-info.json"
    revision = json.loads(info_file.read_text(encoding="utf-8"))["revision"] if info_file.exists() else HfApi().model_info(repository).sha
    snapshot_download(repository, revision=revision, local_dir=MODEL,
                      allow_patterns=["*.json", "*.bin", "*.txt"])
    save_json(MODEL / "model-info.json", {"repository": repository, "revision": revision})
    print(f"Model ready at {MODEL}", flush=True)


def timestamp(seconds):
    milliseconds = round(seconds * 1000)
    hours, remainder = divmod(milliseconds, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    whole, fraction = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{whole:02}.{fraction:03}"


def merge(tracks):
    # Keep each end time independent so simultaneous speech survives sorting.
    return sorted((segment for track in tracks for segment in track),
                  key=lambda segment: (segment["start"], segment["source"], segment["sequence"]))


def export(directory, segments, metadata):
    save_json(directory / "transcript.json", {"metadata": metadata, "segments": segments})
    lines = [f'[{timestamp(s["start"])} – {timestamp(s["end"])}] {s["speaker"]}: {s["text"]}'
             for s in segments]
    temporary = directory / "transcript.txt.tmp"
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(directory / "transcript.txt")


def reserve_run(session):
    parent = session / "transcripts"
    parent.mkdir(exist_ok=True)
    name = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = parent / name
    suffix = 2
    while True:
        try:
            path.mkdir()
            return path
        except FileExistsError:
            path = parent / f"{name}-{suffix}"
            suffix += 1


def transcribe(session, language=None, prompt=None):
    # Disable hub access before importing the inference backend.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    from faster_whisper import WhisperModel
    session = session.resolve()
    manifest = json.loads((session / "session.json").read_text(encoding="utf-8"))
    if manifest.get("version") != 1 or manifest.get("state") != "complete":
        raise ValueError("Choose a completed version-1 recording session.")
    for name in ("mic.caf", "system.caf"):
        if not (session / name).is_file():
            raise ValueError(f"Missing recording: {name}")
    for name in ("model.bin", "config.json", "tokenizer.json", "model-info.json"):
        if not (MODEL / name).is_file():
            raise ValueError("Model is not provisioned. Run: .venv/bin/python transcribe.py download")
    metadata = {
        "engine": "faster-whisper",
        "engine_version": importlib.metadata.version("faster-whisper"),
        "dependencies": {name: importlib.metadata.version(name) for name in
                         ("ctranslate2", "av", "onnxruntime", "tokenizers", "numpy")},
        "model": json.loads((MODEL / "model-info.json").read_text(encoding="utf-8")),
        "settings": {"language": language, "initial_prompt": prompt, "task": "transcribe",
                     "device": "cpu", "compute_type": "int8", "beam_size": 5, "vad_filter": True, "word_timestamps": True},
        "sources": {},
    }
    directory = reserve_run(session)
    save_json(directory / "run.json", {"state": "incomplete", "metadata": metadata})
    print(f"Loading local small model. Results: {directory}", flush=True)
    try:
        model = WhisperModel(str(MODEL), device="cpu", compute_type="int8", local_files_only=True)
        tracks = []
        for source, speaker in (("mic", "Mic"), ("system", "System")):
            audio = session / f"{source}.caf"
            with audio.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            print(f"Transcribing {speaker}...", flush=True)
            segments, info = model.transcribe(str(audio), language=language, initial_prompt=prompt,
                                             beam_size=5, vad_filter=True, word_timestamps=True, task="transcribe")
            track = [{"source": source, "speaker": speaker, "sequence": index,
                      "start": segment.start, "end": segment.end, "text": segment.text.strip()}
                     for index, segment in enumerate(segments)]
            tracks.append(track)
            metadata["sources"][source] = {"file": audio.name, "sha256": digest,
                                           "language": info.language, "duration": info.duration}
            print(f"{speaker}: {len(track)} segments.", flush=True)
        export(directory, merge(tracks), metadata)
        save_json(directory / "run.json", {"state": "complete", "metadata": metadata})
    except BaseException as error:
        save_json(directory / "run.json", {"state": "incomplete", "error": str(error), "metadata": metadata})
        raise
    print(f"Saved {directory / 'transcript.txt'}", flush=True)
    return directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("download", help="Download the multilingual small model once.")
    command = commands.add_parser("transcribe", help="Transcribe a saved session offline.")
    command.add_argument("session", type=Path)
    command.add_argument("--language", help="Language code, for example en. Default: detect per track.")
    command.add_argument("--prompt", help="Context or vocabulary to guide recognition.")
    args = parser.parse_args()
    try:
        if args.command == "download":
            download()
        else:
            transcribe(args.session, args.language, args.prompt)
    except KeyboardInterrupt:
        parser.exit(130, "Transcription interrupted. Run again to create a new result.\n")
    except Exception as error:
        parser.exit(1, f"Transcription error: {error}\n")


if __name__ == "__main__":
    main()
