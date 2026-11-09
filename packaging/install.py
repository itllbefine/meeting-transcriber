#!/usr/bin/env python3
"""Install Meeting Transcriber for the current user (Python 3.11+)."""
import argparse
import hashlib
import json
import zipfile
from datetime import datetime
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


def atomic_text(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        file.write(text)
        temporary = Path(file.name)
    try:
        temporary.chmod(0o755)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def unpack_speaker_model(archive_path, destination):
    # Extract only manifest-listed payloads, verify before activating this version.
    with zipfile.ZipFile(archive_path) as archive:
        info = json.loads(archive.read("community-1/model-info.json"))
        hashes = info["sha256"]
        required = {"config.yaml", "segmentation/pytorch_model.bin", "embedding/pytorch_model.bin",
                    "plda/plda.npz", "plda/xvec_transform.npz", "COMMUNITY-1-LICENSE.txt"}
        if not required.issubset(hashes) or set(info["files"]) != set(hashes):
            raise ValueError("Incomplete bundled speaker model manifest")
        for name, digest in hashes.items():
            path = Path(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                raise ValueError("Invalid bundled model path")
            data = archive.read("community-1/" + name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Bundled model checksum mismatch: {name}")
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (destination / "model-info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")


def install(args):
    if sys.version_info < (3, 11):
        raise RuntimeError("Python 3.11 or newer is required.")
    windows = sys.platform == "win32"
    binary = args.binary or args.resources / ("meeting-recorder.exe" if windows else "meeting-recorder")
    if not binary.is_file():
        raise RuntimeError(f"Recorder binary missing: {binary}")
    for name in ("transcribe.py", "diarization.py", "requirements.txt", "requirements-diarization.txt"):
        if not (args.resources / name).is_file():
            raise RuntimeError(f"Package missing {name}")
    args.bin_dir.mkdir(parents=True, exist_ok=True)
    launcher = args.bin_dir / ("meeting-recorder.cmd" if windows else "meeting-recorder")
    marker = "Meeting Transcriber launcher"
    if launcher.is_symlink():
        if launcher.resolve() != binary.resolve():
            raise RuntimeError(f"An unrelated command already exists at {launcher}")
    elif launcher.exists() and marker not in launcher.read_text(encoding="utf-8", errors="replace"):
        raise RuntimeError(f"An unrelated command already exists at {launcher}")
    version = args.prefix / "versions" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    version.mkdir(parents=True)
    # Build each installation independently; activate only after setup succeeds.
    native = version / binary.name
    shutil.copy2(binary, native)
    if not windows:
        native.chmod(0o755)
    for name in ("transcribe.py", "diarization.py", "requirements.txt", "requirements-diarization.txt"):
        shutil.copy2(args.resources / name, version / name)
    bundle = args.resources / "community-1.zip"
    if bundle.is_file():
        unpack_speaker_model(bundle, version / "models/community-1")
    subprocess.run([sys.executable, "-m", "venv", str(version / ".venv")], check=True)
    python = version / ".venv" / ("Scripts/python.exe" if windows else "bin/python")
    subprocess.run([str(python), "-m", "pip", "install", "-r", str(version / ("requirements-diarization.txt" if bundle.is_file() or getattr(args, "with_diarization", False) else "requirements.txt"))], check=True)
    for notice in args.resources.glob("*LICENSE.txt"):
        shutil.copy2(notice, version / notice.name)
    environment = dict(os.environ, MEETING_RECORDER_MODEL_DIR=str(args.prefix / "models"))
    if not args.skip_model:
        subprocess.run([str(python), str(version / "transcribe.py"), "download"], env=environment, check=True)
    values = {"MEETING_RECORDER_MODEL_DIR": str(args.prefix / "models"),
              "MEETING_RECORDER_RECORDINGS": str(args.recordings_dir)}
    if bundle.is_file():
        values["MEETING_RECORDER_DIARIZATION_DIR"] = str(version / "models")
    if windows:
        def batch(value):
            if any(c in value for c in '\r\n"'):
                raise ValueError("Unsupported character in installation path.")
            return value.replace("%", "%%")
        text = "@echo off\nrem " + marker + "\n"
        text += "".join(f'set "{key}={batch(value)}"\n' for key, value in values.items())
        text += f'"{batch(str(native))}" %*\n'
    else:
        text = "#!/bin/sh\n# " + marker + "\n"
        text += "".join(f"export {key}={shlex.quote(value)}\n" for key, value in values.items())
        text += f"exec {shlex.quote(str(native))} \"$@\"\n"
    atomic_text(launcher, text)
    launcher.chmod(0o755)
    if args.add_path:
        if windows:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                try:
                    old, kind = winreg.QueryValueEx(key, "Path")
                except FileNotFoundError:
                    old, kind = "", winreg.REG_EXPAND_SZ
                entries = [p for p in old.split(";") if p]
                if str(args.bin_dir).casefold() not in [p.casefold() for p in entries]:
                    winreg.SetValueEx(key, "Path", 0, kind, ";".join(entries + [str(args.bin_dir)]))
            # Notify Explorer so newly opened terminals inherit the updated PATH.
            import ctypes
            from ctypes import wintypes
            notify = ctypes.windll.user32.SendMessageTimeoutW
            notify.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                               wintypes.LPCWSTR, wintypes.UINT, wintypes.UINT,
                               ctypes.POINTER(ctypes.c_size_t)]
            notify.restype = ctypes.c_ssize_t
            result = ctypes.c_size_t()
            notify(0xffff, 0x001A, 0, "Environment", 2, 5000, ctypes.byref(result))
        else:
            profile = Path.home() / (".bash_profile" if Path(os.environ.get("SHELL", "")).name == "bash" else ".zprofile")
            line = f"export PATH={shlex.quote(str(args.bin_dir))}:\"$PATH\""
            content = profile.read_text(encoding="utf-8") if profile.exists() else ""
            if line not in content:
                with profile.open("a") as file:
                    file.write("\n# Meeting Transcriber command\n" + line + "\n")
    print(f"Installed {launcher}\nRecordings: {args.recordings_dir}")
    print("Open a new Terminal or PowerShell window, then run: meeting-recorder --meters")
    if not args.add_path and str(args.bin_dir) not in os.environ.get("PATH", "").split(os.pathsep):
        print(f"Add {args.bin_dir} to PATH, or invoke the launcher using its full path.")


def main():
    windows = sys.platform == "win32"
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) if windows else Path.home() / "Library/Application Support"
    default_prefix = base / "Meeting Transcriber"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resources", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--prefix", type=Path, default=default_prefix)
    parser.add_argument("--bin-dir", type=Path, default=default_prefix / "bin" if windows else Path.home() / ".local/bin")
    parser.add_argument("--recordings-dir", type=Path, default=Path.home() / "Documents/Meeting Recordings")
    parser.add_argument("--add-path", action="store_true", help="Add the command directory to your login PATH.")
    parser.add_argument("--skip-model", action="store_true", help="Install for recording-only testing; automatic transcription needs a model.")
    parser.add_argument("--with-diarization", action="store_true", help="Install optional local speaker detection dependencies.")
    args = parser.parse_args()
    for field in ("resources", "prefix", "bin_dir", "recordings_dir", "binary"):
        value = getattr(args, field)
        if value is not None:
            setattr(args, field, value.expanduser().resolve())
    try:
        install(args)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Installation failed: {error}\n")


if __name__ == "__main__":
    main()
