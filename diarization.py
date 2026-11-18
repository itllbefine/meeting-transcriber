"""Optional local Community-1 inference and conservative word attribution."""
import importlib.metadata
import json
import math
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


PAUSE_SECONDS = 1.0


def timed_units(segment):
    words = getattr(segment, "words", None)
    reason = "missing_word_timestamps"
    if words:
        units = [(w.start, w.end, w.word) for w in words]
        valid = all(isinstance(t, (int, float)) and math.isfinite(t)
                    for start, end, _ in units for t in (start, end))
        valid = valid and all(0 <= start <= end for start, end, _ in units)
        valid = valid and all(a[0] <= b[0] and a[1] <= b[1] for a, b in zip(units, units[1:]))
        if valid:
            if "".join(text for _, _, text in units).strip() == segment.text.strip():
                return units, None
            reason = "word_text_mismatch"
        else:
            reason = "invalid_word_timestamps"
    return [(segment.start, segment.end, segment.text)], reason


def attribute(segments, turns, source, label):
    """Group timed words by speaker and pauses; turns=None retains source labels.

    Retain source segment bounds when word timing/text is unusable, explicitly
    marking that fallback. Never invent word boundaries or trim a long word.
    """
    result = []
    for segment in segments:
        units, fallback = timed_units(segment)
        current = None
        for start, end, text in units:
            candidates = sorted({t["speaker"] for t in (turns or []) if min(end, t["end"]) > max(start, t["start"])})
            attribution = "assigned" if len(candidates) == 1 else "ambiguous" if candidates else "unknown"
            speaker = candidates[0] if len(candidates) == 1 else " / ".join(candidates) + " (uncertain)" if candidates else "Unknown speaker"
            key = (speaker, attribution) if turns is not None else (label, None)
            word = {"start": start, "end": end, "text": text}
            if turns is not None:
                word["speaker_candidates"] = candidates
            if current is None or current["key"] != key or start - current["end"] > PAUSE_SECONDS:
                current = {"key": key, "source": source,
                           "speaker": f"{label} · {speaker}" if turns is not None else label,
                           "sequence": len(result), "start": start, "end": end, "text": text,
                           "timing": "segment_fallback" if fallback else "words",
                           "asr_segment": {"start": segment.start, "end": segment.end},
                           "words": [] if fallback else [word]}
                if fallback:
                    current["timing_fallback_reason"] = fallback
                if turns is not None:
                    current["attribution"] = attribution
                result.append(current)
            else:
                current["end"] = end
                current["text"] += text
                current["words"].append(word)
    for item in result:
        item.pop("key")
        item["text"] = item["text"].strip()
    return result
