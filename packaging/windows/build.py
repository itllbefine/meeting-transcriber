"""Stage a self-contained Windows x64 payload (run with CPython 3.14 on Windows)."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'dist/windows-installer'
PAYLOAD = OUT / 'payload'
PYTHON_URL = 'https://www.python.org/ftp/python/3.14.3/python-3.14.3-embed-amd64.zip'
PYTHON_SHA = 'ad4961a479dedbeb7c7d113253f8db1b1935586b73c27488712beec4f2c894e6'
MODEL_REVISION = '536b0662742c02347bc0e980a01041f333bce120'
SPEAKER_SHA = '286d02e4c7e0965df601a485a07bdc76d826ce502fef4369755ff9444ba7b3e8'


def main():
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 14):
        raise RuntimeError('Build on Windows x64 with Python 3.14.')
    PAYLOAD.mkdir(parents=True, exist_ok=True)
    subprocess.run(['dotnet', 'publish', str(ROOT / 'windows/MeetingRecorder'), '-c', 'Release',
                    '-r', 'win-x64', '--self-contained', 'true', '-p:PublishSingleFile=true',
                    '-p:IncludeNativeLibrariesForSelfExtract=true', '-o', str(PAYLOAD)], check=True)
    archive = OUT / 'python.zip'
    urllib.request.urlretrieve(PYTHON_URL, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != PYTHON_SHA:
        raise RuntimeError('Python download checksum mismatch')
    with zipfile.ZipFile(archive) as package:
        package.extractall(PAYLOAD / 'python')
    (PAYLOAD / 'python/python314._pth').write_text('python314.zip\n.\n..\nLib/site-packages\nimport site\n')
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--target',
                    str(PAYLOAD / 'python/Lib/site-packages'), '-r', str(ROOT / 'requirements-diarization.txt')], check=True)
    # App-local MSVC runtime avoids requiring an administrator-installed redistributable.
    vs = Path('C:/Program Files/Microsoft Visual Studio')
    candidates = sorted(vs.glob('*/Enterprise/VC/Redist/MSVC/*/x64/Microsoft.VC*.CRT'))
    if not candidates:
        raise RuntimeError('Visual Studio redistributable CRT files not found')
    for dll in candidates[-1].glob('*.dll'):
        shutil.copy2(dll, PAYLOAD / 'python' / dll.name)
    for name in ('transcribe.py', 'diarization.py', 'README.md', 'requirements.txt', 'requirements-diarization.txt'):
        shutil.copy2(ROOT / name, PAYLOAD / name)
    for notice in (ROOT / 'packaging').glob('*LICENSE.txt'):
        shutil.copy2(notice, PAYLOAD / notice.name)
    speaker = ROOT / 'dist/community-1.zip'
    if hashlib.sha256(speaker.read_bytes()).hexdigest() != SPEAKER_SHA:
        raise RuntimeError('Speaker bundle checksum mismatch')
    spec = importlib.util.spec_from_file_location('installer', ROOT / 'packaging/install.py')
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    installer.unpack_speaker_model(speaker, PAYLOAD / 'models/community-1')
    from huggingface_hub import snapshot_download
    small = OUT / 'small'
    snapshot_download('Systran/faster-whisper-small', revision=MODEL_REVISION, local_dir=small,
                      allow_patterns=['*.bin', '*.json', '*.txt', 'README.md'])
    shutil.rmtree(small / '.cache', ignore_errors=True)
    (small / 'model-info.json').write_text(json.dumps({'repository': 'Systran/faster-whisper-small', 'revision': MODEL_REVISION}))
    shutil.copy2(ROOT / 'packaging/WHISPER-LICENSE.txt', small / 'WHISPER-LICENSE.txt')
    # Ship dependency notices in their dist-info directories and a version inventory.
    subprocess.run([sys.executable, '-m', 'pip', 'list', '--path', str(PAYLOAD / 'python/Lib/site-packages'),
                    '--format=json'], check=True, stdout=(PAYLOAD / 'python-packages.json').open('w'))
    build_id = os.environ.get('GITHUB_SHA', 'local')[:12]
    (OUT / 'meeting-recorder.cmd').write_text('@echo off\n"%~dp0versions\\' + build_id + '\\meeting-recorder.exe" %*\n')
    compiler = Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'Inno Setup 6/ISCC.exe'
    subprocess.run([str(compiler), '/DBuildId=' + build_id, str(ROOT / 'packaging/windows/setup.iss')], check=True)


if __name__ == '__main__':
    main()
