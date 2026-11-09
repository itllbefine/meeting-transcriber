import hashlib
import json
from fractions import Fraction
from pathlib import Path
import sys
import tempfile
import types
import unittest
import wave
from unittest.mock import patch

import av
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import transcribe


class ImportTests(unittest.TestCase):
    def test_stereo_default_and_explicit_channel_split(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "stereo.wav"
            samples = np.tile(np.array([4000, 12000], dtype="<i2"), (4410, 1))
            with wave.open(str(source), "wb") as file:
                file.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
                file.writeframes(samples.tobytes())
            before = hashlib.sha256(source.read_bytes()).hexdigest()
            sources, _ = transcribe.extract_media(source, root)
            self.assertEqual(len(sources), 1)
            self.assertEqual(sources[0].channels, 2)
            with wave.open(str(sources[0].audio)) as file:
                self.assertEqual(file.getnchannels(), 1)
                self.assertEqual(file.getnframes(), 1600)
            split, _ = transcribe.extract_media(source, root, True)
            self.assertEqual(len(split), 2)
            for channel, expected in enumerate((4000, 12000)):
                with wave.open(str(split[channel].audio)) as file:
                    actual = np.frombuffer(file.readframes(1600), dtype="<i2")
                    np.testing.assert_allclose(actual[32:-32], np.full(1536, expected), atol=1)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)

    def test_video_multistream_offsets_and_internal_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "two-streams.mkv"
            with av.open(str(source), "w") as output:
                video = output.add_stream("mpeg4", rate=1)
                video.width = video.height = 16
                video.pix_fmt = "yuv420p"
                streams = [output.add_stream("pcm_s16le", rate=16000) for _ in range(2)]
                for stream in streams:
                    stream.layout = "mono"
                frame = av.VideoFrame.from_ndarray(np.zeros((16, 16, 3), dtype=np.uint8), format="rgb24")
                frame.pts = 0
                for packet in video.encode(frame):
                    output.mux(packet)
                for packet in video.encode(None):
                    output.mux(packet)
                for index, stream in enumerate(streams):
                    for start in (index * 16000, index * 16000 + 32000):
                        frame = av.AudioFrame.from_ndarray(np.full((1, 1600), 8000, dtype=np.int16),
                                                          format="s16", layout="mono")
                        frame.sample_rate = 16000
                        frame.time_base = Fraction(1, 16000)
                        frame.pts = start
                        for packet in stream.encode(frame):
                            output.mux(packet)
                    for packet in stream.encode(None):
                        output.mux(packet)
            sources, origin = transcribe.extract_media(source, root)
            self.assertEqual(len(sources), 2)
            self.assertEqual(origin, 0)
            for index, audio in enumerate(sources):
                with wave.open(str(audio.audio)) as file:
                    samples = np.frombuffer(file.readframes(file.getnframes()), dtype="<i2")
                active = np.flatnonzero(samples)
                self.assertEqual(active[0], index * 16000)
                self.assertEqual(active[-1], index * 16000 + 33599)
                self.assertTrue(np.all(samples[index * 16000 + 1600:index * 16000 + 32000] == 0))

    def test_preferences_override_and_missing_model(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(transcribe, "MODEL_ROOT", Path(directory)):
            self.assertEqual(transcribe.selected_model(), "small")
            for name in transcribe.MODEL_NAMES:
                model = Path(directory) / name
                model.mkdir()
                for file in transcribe.MODEL_FILES:
                    (model / file).write_text("{}")
            transcribe.use_model("medium")
            self.assertEqual(transcribe.selected_model(), "medium")
            self.assertEqual(transcribe.selected_model("large-v3"), "large-v3")
            self.assertEqual(transcribe.selected_model(), "medium")
            (Path(directory) / "large-v3/model.bin").unlink()
            with self.assertRaisesRegex(ValueError, "Download it first"):
                transcribe.use_model("large-v3")
            self.assertEqual(transcribe.selected_model(), "medium")

    def test_import_through_transcription_with_saved_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "speech.wav"
            with wave.open(str(source), "wb") as file:
                file.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                file.writeframes(np.full(16000, 8000, dtype="<i2").tobytes())
            before = source.read_bytes()
            models = root / "models"
            model = models / "medium"
            model.mkdir(parents=True)
            for name in transcribe.MODEL_FILES:
                (model / name).write_text("{}")
            segment = types.SimpleNamespace(start=0.1, end=0.9, text="Hello")
            info = types.SimpleNamespace(language="en", duration=1)
            with patch.object(transcribe, "MODEL_ROOT", models), patch("faster_whisper.WhisperModel") as backend:
                transcribe.use_model("medium")
                backend.return_value.transcribe.return_value = ([segment], info)
                result = transcribe.transcribe(source)
                self.assertEqual(backend.call_args.args[0], str(model))
            data = json.loads((result / "transcript.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data["segments"]), 1)
            self.assertEqual(data["segments"][0]["source"], "audio-1")
            self.assertEqual(data["metadata"]["model"]["name"], "medium")
            self.assertEqual(source.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
