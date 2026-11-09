"""Optional local Community-1 inference and conservative word attribution."""
import importlib.metadata
import json
import os
import warnings
from pathlib import Path

REPOSITORY = "pyannote/speaker-diarization-community-1"
NAME = "community-1"


def ready(root):
    directory = root / NAME
    marker = directory / "model-info.json"
    if not marker.is_file():
        return False
    info = json.loads(marker.read_text(encoding="utf-8"))
    return all((directory / item).is_file() for item in info["files"])


def download(root):
    from filelock import FileLock
    from huggingface_hub import HfApi, snapshot_download
    from transcribe import save_json
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(str(root / ".community-1.download.lock")):
        if not ready(root):
            try:
                revision = HfApi().model_info(REPOSITORY).sha
                directory = Path(snapshot_download(REPOSITORY, revision=revision, local_dir=root / NAME))
            except Exception as error:
                raise RuntimeError("Community-1 download failed. Accept its conditions on Hugging Face and sign in with hf auth login using this installation's HF_HOME.") from error
            files = [str(p.relative_to(directory)) for p in directory.rglob("*")
                     if p.is_file() and ".cache" not in p.parts and p.name != "model-info.json"]
            save_json(directory / "model-info.json", {"repository": REPOSITORY, "revision": revision, "files": files})
    print(f"Diarization model ready at {root / NAME}", flush=True)


class Diarizer:
    def __init__(self, root):
        if not ready(root):
            raise ValueError("Download the speaker model first: meeting-recorder models download community-1")
        os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        try:
            # We supply decoded tensors; pyannote's optional file decoder is unused.
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="\n?torchcodec is not installed correctly.*", category=UserWarning)
                from pyannote.audio import Pipeline
        except ImportError as error:
            raise RuntimeError("Diarization dependencies are missing. Reinstall with --with-diarization.") from error
        self.pipeline = Pipeline.from_pretrained(str(root / NAME))
        self.metadata = {"engine": "pyannote.audio", "engine_version": importlib.metadata.version("pyannote.audio"),
                         "model": json.loads((root / NAME / "model-info.json").read_text(encoding="utf-8")),
                         "device": "cpu", "speaker_scope": "per source"}

    def run(self, audio, speakers=None):
        import torch
        from faster_whisper.audio import decode_audio
        waveform = torch.from_numpy(decode_audio(str(audio), sampling_rate=16000)).unsqueeze(0)
        output = self.pipeline({"waveform": waveform, "sample_rate": 16000},
                               **({"num_speakers": speakers} if speakers else {}))
        turns = sorted(((turn.start, turn.end, speaker)
                        for turn, _, speaker in output.speaker_diarization.itertracks(yield_label=True)))
        labels = {}
        result = []
        for start, end, speaker in turns:
            labels.setdefault(speaker, f"Speaker {len(labels) + 1}")
            result.append({"start": start, "end": end, "speaker": labels[speaker]})
        return result


def attribute(segments, turns, source, label):
    """Split on word-level attribution changes without duplicating recognized text.

    More than one intersecting speaker is conservatively marked ambiguous, even
    at a turn boundary. No intersection is unknown; never infer a nearby speaker.
    """
    result = []
    for segment in segments:
        words = getattr(segment, "words", None)
        units = [(w.start, w.end, w.word) for w in words] if words else [(segment.start, segment.end, segment.text)]
        current = None
        for start, end, text in units:
            candidates = sorted({t["speaker"] for t in turns if min(end, t["end"]) > max(start, t["start"])})
            attribution = "assigned" if len(candidates) == 1 else "ambiguous" if candidates else "unknown"
            speaker = candidates[0] if len(candidates) == 1 else " / ".join(candidates) + " (uncertain)" if candidates else "Unknown speaker"
            key = (speaker, attribution)
            word = {"start": start, "end": end, "text": text, "speaker_candidates": candidates}
            if current is None or current["key"] != key:
                current = {"key": key, "source": source, "speaker": f"{label} · {speaker}",
                           "sequence": len(result), "start": start, "end": end, "text": text,
                           "attribution": attribution, "words": [word]}
                result.append(current)
            else:
                current["end"] = end
                current["text"] += text
                current["words"].append(word)
    for item in result:
        item.pop("key")
        item["text"] = item["text"].strip()
    return result
