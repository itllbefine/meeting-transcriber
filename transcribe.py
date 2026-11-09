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
import tempfile
import wave
from contextlib import ExitStack
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parent
MODEL_ROOT = Path(os.environ.get("MEETING_RECORDER_MODEL_DIR", str(ROOT / "models")))
DIARIZATION_ROOT = Path(os.environ.get("MEETING_RECORDER_DIARIZATION_DIR", str(MODEL_ROOT)))
MODEL_NAMES = ("small", "medium", "large-v3")
MODEL_FILES = ("model.bin", "config.json", "tokenizer.json", "model-info.json")
os.environ.setdefault("HF_HOME", str(MODEL_ROOT / ".hub"))


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.write("\n")
        temporary = Path(file.name)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def model_ready(name):
    return all((MODEL_ROOT / name / file).is_file() for file in MODEL_FILES)


def selected_model(override=None):
    if override is not None:
        name = override
    elif (MODEL_ROOT / "preferences.json").exists():
        name = json.loads((MODEL_ROOT / "preferences.json").read_text(encoding="utf-8"))["model"]
    else:
        name = "small"
    if name not in MODEL_NAMES:
        raise ValueError(f"Unsupported model {name!r}; choose small, medium or large-v3.")
    return name


def download(name="small"):
    if name not in MODEL_NAMES:
        raise ValueError("Unknown model.")
    from filelock import FileLock
    MODEL_ROOT.mkdir(parents=True, exist_ok=True)
    with FileLock(str(MODEL_ROOT / f".{name}.download.lock")):
        directory = MODEL_ROOT / name
        if not model_ready(name):
            from huggingface_hub import HfApi, snapshot_download
            repository = f"Systran/faster-whisper-{name}"
            revision = HfApi().model_info(repository).sha
            snapshot_download(repository, revision=revision, local_dir=directory,
                              allow_patterns=["*.json", "*.bin", "*.txt"])
            save_json(directory / "model-info.json", {"repository": repository, "revision": revision})
        print(f"Model ready at {directory}", flush=True)


def use_model(name):
    if not model_ready(name):
        raise ValueError(f"Download it first: meeting-recorder models download {name}")
    save_json(MODEL_ROOT / "preferences.json", {"model": name})
    print(f"Default transcription model: {name}")


@dataclass
class AudioSource:
    id: str
    label: str
    audio: Path
    original: Path
    stream: int | None = None
    channel: int | None = None
    channels: int | None = None


def write_audio_frame(writer, samples, start, cursor):
    # Gaps and stream offsets stay on the container timeline.
    gap = max(0, start - cursor)
    while gap:
        count = min(gap, 16000)
        writer.writeframesraw(bytes(count * 2))
        cursor += count
        gap -= count
    skip = max(0, cursor - start)
    if skip < len(samples):
        remaining = samples[skip:].astype("<i2", copy=False)
        writer.writeframesraw(remaining.tobytes())
        cursor += len(remaining)
    return cursor


def extract_media(path, workspace, split_channels=False, prefix="audio", label="Audio"):
    import av
    sources = []
    with av.open(str(path), options={"protocol_whitelist": "file"}) as container:
        streams = list(container.streams.audio)
        if not streams:
            raise ValueError(f"No audio streams found in {path.name}.")
        starts = [float(stream.start_time * stream.time_base) for stream in streams if stream.start_time is not None]
        origin = float(container.start_time / av.time_base) if container.start_time is not None else min(starts, default=0)
        stream_indices = [stream.index for stream in streams]
    for number, stream_index in enumerate(stream_indices, 1):
        with av.open(str(path), options={"protocol_whitelist": "file"}) as container, ExitStack() as stack:
            stream = container.streams[stream_index]
            channels = stream.codec_context.channels
            if channels < 1:
                raise ValueError("Could not determine audio channel layout.")
            print(f"Preparing {label} {number} ({channels} channels)...", flush=True)
            layout = stream.codec_context.layout.name if split_channels else "mono"
            count = channels if split_channels else 1
            writers = []
            cursors = [0] * count
            for channel in range(count):
                identifier = f"{prefix}-{number}" + (f"-channel-{channel + 1}" if split_channels else "")
                speaker = f"{label} {number}" + (f" Channel {channel + 1}" if split_channels else "")
                audio = workspace / f"{identifier}.wav"
                writer = stack.enter_context(wave.open(str(audio), "wb"))
                writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                writers.append(writer)
                sources.append(AudioSource(identifier, speaker, audio, path, stream_index,
                                           channel + 1 if split_channels else None, channels))
            resampler = av.AudioResampler(format="s16p", layout=layout, rate=16000)
            def write_frames(frames):
                for frame in frames:
                    samples = frame.to_ndarray()
                    if len(samples) != count:
                        raise ValueError("Audio channel layout changed while decoding.")
                    start = round((float(frame.pts * frame.time_base) - origin) * 16000) if frame.pts is not None else cursors[0]
                    for channel, writer in enumerate(writers):
                        cursors[channel] = write_audio_frame(writer, samples[channel], start, cursors[channel])
            for frame in container.decode(stream):
                write_frames(resampler.resample(frame))
            write_frames(resampler.resample(None))
            if not any(cursors):
                raise ValueError(f"Audio stream {stream_index} contains no decodable samples.")
    return sources, origin


def input_sources(path, workspace, split_channels):
    if path.is_file():
        return extract_media(path, workspace, split_channels)
    if not path.is_dir():
        raise ValueError(f"Input does not exist: {path}")
    manifest = json.loads((path / "session.json").read_text(encoding="utf-8"))
    if manifest.get("version") != 1 or manifest.get("state") != "complete":
        raise ValueError("Choose a completed version-1 recording session.")
    sources = []
    for identifier, label in (("mic", "Mic"), ("system", "System")):
        audio = path / f"{identifier}.caf"
        if not audio.is_file():
            raise ValueError(f"Missing recording: {audio.name}")
        if split_channels:
            extracted, _ = extract_media(audio, workspace, True, identifier, label)
            sources.extend(extracted)
        else:
            sources.append(AudioSource(identifier, label, audio, audio))
    return sources, 0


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


def reserve_run(session, output=None):
    parent = output or session / "transcripts"
    parent.mkdir(parents=True, exist_ok=True)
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


def transcribe(session, language=None, prompt=None, model_name=None, split_channels=False, output=None, diarize=False, speakers=None):
    if speakers is not None and (not diarize or speakers < 1):
        raise ValueError("--speakers requires --diarize and a positive count.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    from faster_whisper import WhisperModel
    session = session.resolve()
    name = selected_model(model_name)
    if not model_ready(name):
        raise ValueError(f"Model {name} is not downloaded. Run: meeting-recorder models download {name}")
    model_path = MODEL_ROOT / name
    with tempfile.TemporaryDirectory(prefix="meeting-transcribe-") as temporary:
        sources, origin = input_sources(session, Path(temporary), split_channels)
        metadata = {
            "engine": "faster-whisper",
            "engine_version": importlib.metadata.version("faster-whisper"),
            "dependencies": {package: importlib.metadata.version(package) for package in
                             ("ctranslate2", "av", "onnxruntime", "tokenizers", "numpy")},
            "model": {"name": name, **json.loads((model_path / "model-info.json").read_text(encoding="utf-8"))},
            "input": str(session), "timeline_origin_seconds": origin,
            "settings": {"language": language, "initial_prompt": prompt, "task": "transcribe",
                         "device": "cpu", "compute_type": "int8", "beam_size": 5,
                         "vad_filter": True, "word_timestamps": True, "split_channels": split_channels},
            "sources": {},
        }
        if output is None and session.is_file():
            output = session.with_name(session.name + ".transcripts")
        directory = reserve_run(session, output)
        save_json(directory / "run.json", {"state": "incomplete", "metadata": metadata})
        print(f"Loading local {name} model. Results: {directory}", flush=True)
        try:
            diarizer = None
            if diarize:
                from diarization import Diarizer
                print("Loading local speaker model...", flush=True)
                diarizer = Diarizer(DIARIZATION_ROOT)
                metadata["diarization"] = {**diarizer.metadata, "requested_speakers": speakers}
            model = WhisperModel(str(model_path), device="cpu", compute_type="int8", local_files_only=True)
            tracks, hashes = [], {}
            for source in sources:
                if source.original not in hashes:
                    with source.original.open("rb") as file:
                        hashes[source.original] = hashlib.file_digest(file, "sha256").hexdigest()
                print(f"Transcribing {source.label}...", flush=True)
                segments, info = model.transcribe(str(source.audio), language=language, initial_prompt=prompt,
                                                 beam_size=5, vad_filter=True, word_timestamps=True, task="transcribe")
                segments = list(segments)
                turns = None
                if diarizer:
                    from diarization import attribute
                    print(f"Detecting speakers in {source.label}...", flush=True)
                    turns = diarizer.run(source.audio, speakers)
                    track = attribute(segments, turns, source.id, source.label)
                else:
                    track = [{"source": source.id, "speaker": source.label, "sequence": index,
                              "start": segment.start, "end": segment.end, "text": segment.text.strip()}
                             for index, segment in enumerate(segments)]
                tracks.append(track)
                metadata["sources"][source.id] = {
                    "file": str(source.original), "sha256": hashes[source.original],
                    "stream_index": source.stream, "channel": source.channel, "original_channels": source.channels,
                    "language": info.language, "duration": info.duration,
                }
                if turns is not None:
                    metadata["sources"][source.id]["speaker_turns"] = turns
                print(f"{source.label}: {len(track)} segments.", flush=True)
            export(directory, merge(tracks), metadata)
            save_json(directory / "run.json", {"state": "complete", "metadata": metadata})
        except BaseException as error:
            save_json(directory / "run.json", {"state": "incomplete", "error": str(error), "metadata": metadata})
            raise
        print(f"Saved {directory / 'transcript.txt'}", flush=True)
        return directory


def main():
    parser = argparse.ArgumentParser(prog="meeting-recorder", description="Local model management and audio/video transcription.")
    commands = parser.add_subparsers(dest="command", required=True)
    provision = commands.add_parser("download", help="Download a model explicitly.")
    provision.add_argument("model", nargs="?", choices=MODEL_NAMES, default="small")
    models = commands.add_parser("models", help="List, download or select a model.")
    actions = models.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    for action in ("download", "use"):
        action_parser = actions.add_parser(action)
        action_parser.add_argument("model", choices=MODEL_NAMES + (("community-1",) if action == "download" else ()))
    command = commands.add_parser("transcribe", help="Transcribe a recording folder or local audio/video file.")
    command.add_argument("session", type=Path)
    command.add_argument("--model", choices=MODEL_NAMES, help="Override the saved model for this run.")
    command.add_argument("--language", help="Language code, for example en. Default: detect per source.")
    command.add_argument("--prompt", help="Context or vocabulary to guide recognition.")
    command.add_argument("--split-channels", action="store_true", help="Treat each channel as a separate source.")
    command.add_argument("--output-dir", type=Path, help="Parent directory for timestamped transcript runs.")
    command.add_argument("--diarize", action="store_true", help="Detect speakers locally within each source.")
    command.add_argument("--speakers", type=int, help="Known speaker count per source; requires --diarize.")
    args = parser.parse_args()
    try:
        if args.command == "download" or (args.command == "models" and args.action == "download"):
            if args.model == "community-1":
                from diarization import download as download_speakers
                download_speakers(DIARIZATION_ROOT)
            else:
                download(args.model)
        elif args.command == "models":
            if args.action == "use":
                use_model(args.model)
            else:
                for name in MODEL_NAMES:
                    status = "downloaded" if model_ready(name) else "not downloaded"
                    default = " (default)" if name == selected_model() else ""
                    print(f"{name}: {status}{default}")
                from diarization import ready
                print("community-1 (speaker detection): " + ("downloaded" if ready(DIARIZATION_ROOT) else "not downloaded"))
        else:
            transcribe(args.session, args.language, args.prompt, args.model, args.split_channels, args.output_dir, args.diarize, args.speakers)
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Run again to create a new result.\n")
    except Exception as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
