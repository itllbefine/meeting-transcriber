import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transcribe import export, merge, reserve_run, timestamp
import transcribe


class TranscriptTests(unittest.TestCase):
    def test_overlap_unicode_and_repeated_runs(self):
        mic = {"start": 0.5, "end": 4, "source": "mic", "speaker": "Mic",
               "sequence": 0, "text": "Café, budget?"}
        system = {"start": 1.0, "end": 2.5, "source": "system", "speaker": "System",
                  "sequence": 0, "text": 'Yes, "please".'}
        segments = merge([[system], [mic]])
        self.assertEqual(segments, [mic, system])
        self.assertGreater(segments[0]["end"], segments[1]["start"])
        with tempfile.TemporaryDirectory() as temp:
            first = reserve_run(Path(temp))
            export(first, segments, {"engine": "fixture"})
            before = (first / "transcript.json").read_bytes()
            second = reserve_run(Path(temp))
            export(second, [], {})
            self.assertNotEqual(first, second)
            self.assertEqual((first / "transcript.json").read_bytes(), before)
            self.assertEqual(json.loads(before)["segments"], segments)
            self.assertIn("Café", (first / "transcript.txt").read_text(encoding="utf-8"))
        self.assertEqual(timestamp(3599.9999), "01:00:00.000")

    def test_failure_retry_and_source_preservation(self):
        with tempfile.TemporaryDirectory() as temp:
            session = Path(temp)
            (session / "session.json").write_text('{"version":1,"state":"complete"}')
            for name in ("mic.caf", "system.caf"):
                (session / name).write_bytes(b"original audio")
            model = session / "models" / "small"
            model.mkdir(parents=True)
            for name in ("model.bin", "config.json", "tokenizer.json"):
                (model / name).touch()
            (model / "model-info.json").write_text('{"revision":"fixture"}')
            with patch.object(transcribe, "MODEL_ROOT", model.parent):
                with patch("faster_whisper.WhisperModel", side_effect=RuntimeError("load failed")):
                    with self.assertRaisesRegex(RuntimeError, "load failed"):
                        transcribe.transcribe(session)
                failed = next((session / "transcripts").iterdir())
                self.assertEqual(json.loads((failed / "run.json").read_text(encoding="utf-8"))["state"], "incomplete")
                info = types.SimpleNamespace(language="en", duration=3)
                segment = types.SimpleNamespace(start=0.5, end=2.5, text="Hello.")
                with patch("faster_whisper.WhisperModel") as backend:
                    backend.return_value.transcribe.return_value = ([segment], info)
                    result = transcribe.transcribe(session)
                    self.assertTrue(backend.call_args.kwargs["local_files_only"])
                with patch("faster_whisper.WhisperModel") as backend, patch("diarization.Diarizer") as diarizer:
                    backend.return_value.transcribe.return_value = ([segment], info)
                    diarizer.return_value.metadata = {"engine": "fixture"}
                    turns = [{"start": 0, "end": 3, "speaker": "Speaker 1"}]
                    diarizer.return_value.run.return_value = turns
                    diarized = transcribe.transcribe(session, diarize=True, speakers=2)
                    data = json.loads((diarized / "transcript.json").read_text(encoding="utf-8"))
                    self.assertEqual(data["metadata"]["sources"]["mic"]["speaker_turns"], turns)
                    self.assertEqual(data["segments"][0]["speaker"], "Mic · Speaker 1")
                    self.assertEqual(diarizer.return_value.run.call_args.args[1], 2)
                with self.assertRaises(ValueError):
                    transcribe.transcribe(session, speakers=2)
                self.assertNotEqual(result, failed)
                self.assertEqual(json.loads((result / "run.json").read_text(encoding="utf-8"))["state"], "complete")
                for name in ("mic.caf", "system.caf"):
                    self.assertEqual((session / name).read_bytes(), b"original audio")


if __name__ == "__main__":
    unittest.main()
