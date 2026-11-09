import argparse
import hashlib
import json
import zipfile
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("meeting_install", Path(__file__).resolve().parents[1] / "packaging/install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def test_bundled_model_checksums_and_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            names = ["config.yaml", "segmentation/pytorch_model.bin", "embedding/pytorch_model.bin",
                     "plda/plda.npz", "plda/xvec_transform.npz", "COMMUNITY-1-LICENSE.txt"]
            digest = hashlib.sha256(b"fixture").hexdigest()
            def make(extra=None, corrupt=False):
                hashes = {name: digest for name in names}
                if extra: hashes[extra] = digest
                with zipfile.ZipFile(root / "model.zip", "w") as archive:
                    archive.writestr("community-1/model-info.json", json.dumps({"files": list(hashes), "sha256": hashes}))
                    for name in hashes:
                        archive.writestr("community-1/" + name, b"bad" if corrupt else b"fixture")
            make()
            installer.unpack_speaker_model(root / "model.zip", root / "good")
            self.assertEqual((root / "good/config.yaml").read_bytes(), b"fixture")
            make(corrupt=True)
            with self.assertRaisesRegex(ValueError, "checksum"):
                installer.unpack_speaker_model(root / "model.zip", root / "bad")
            make(extra="../escape")
            with self.assertRaisesRegex(ValueError, "path"):
                installer.unpack_speaker_model(root / "model.zip", root / "unsafe")
            self.assertFalse((root / "escape").exists())

    def test_failed_update_preserves_launcher_and_quoted_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "user's folder"
            resources = root / "resources"
            resources.mkdir(parents=True)
            binary = resources / ("meeting-recorder.exe" if sys.platform == "win32" else "meeting-recorder")
            binary.write_text('#!/bin/sh\nprintf "%s\\n" "$MEETING_RECORDER_RECORDINGS" "$@"\n')
            binary.chmod(0o755)
            for name in ("transcribe.py", "diarization.py", "requirements.txt", "requirements-diarization.txt"):
                (resources / name).write_text("")
            args = argparse.Namespace(binary=binary, resources=resources, prefix=root / "app",
                                      bin_dir=root / "bin", recordings_dir=root / "audio",
                                      skip_model=True, add_path=False)
            with patch.object(installer.subprocess, "run"):
                installer.install(args)
            command = args.bin_dir / ("meeting-recorder.cmd" if sys.platform == "win32" else "meeting-recorder")
            before = command.read_bytes()
            if sys.platform != "win32":
                result = subprocess.run([str(command), "argument with spaces"], capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout.splitlines(), [str(args.recordings_dir), "argument with spaces"])
            with patch.object(installer.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "pip")):
                with self.assertRaises(subprocess.CalledProcessError):
                    installer.install(args)
            self.assertEqual(command.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
