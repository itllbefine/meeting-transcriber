"""Exercise the actual Windows installer without a system Python on PATH."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import winreg

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'dist/windows-installer'
SETUP = OUT / 'Meeting-Transcriber-Windows-x64-Setup.exe'


def user_path():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as key:
        return winreg.QueryValueEx(key, 'Path')[0]


def main():
    # Preserve empty entries/trailing separators too, not just ordinary PATHs.
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment', 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, 'Path', 0, winreg.REG_EXPAND_SZ, user_path() + ';;')
    original_path = user_path()
    with tempfile.TemporaryDirectory(prefix='meeting setup ') as temporary:
        app = Path(temporary) / 'installed app'
        env = dict(os.environ, PATH=os.environ['SystemRoot'] + '\\System32', HF_HUB_OFFLINE='1',
                   HF_HOME=str(Path(temporary) / 'empty-hf'), PYANNOTE_METRICS_ENABLED='0')
        for name in ('HF_TOKEN', 'HUGGING_FACE_HUB_TOKEN', 'PYTHONPATH', 'PYTHONHOME'):
            env.pop(name, None)
        def install(log):
            print('Running setup: ' + log, flush=True)
            subprocess.run([str(SETUP), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
                            '/DIR=' + str(app), '/LOG=' + str(OUT / log)], check=True, env=env)
        install('install.log')
        assert str(app).lower() in [p.lower() for p in user_path().split(';')]
        runtime = next((app / 'versions').iterdir())
        python = runtime / 'python/python.exe'
        command = app / 'meeting-recorder.cmd'
        def cli(*args):
            return subprocess.run([str(command), *args], check=True, env=env, capture_output=True, text=True).stdout
        assert 'small: downloaded' in cli('models', 'list')
        assert 'community-1 (speaker detection): downloaded' in cli('models', 'list')
        cli('--self-test')
        # Block Python sockets, load both local models and run the entire export flow.
        code = '''import os, socket, wave, pathlib, json
socket.socket.connect=lambda *a, **k: (_ for _ in ()).throw(RuntimeError('Network blocked'))
os.environ['MEETING_RECORDER_MODEL_DIR']=str(pathlib.Path(os.environ['LOCALAPPDATA'])/'Meeting Transcriber/models')
os.environ['MEETING_RECORDER_DIARIZATION_DIR']=str(pathlib.Path.cwd()/'models')
from transcribe import transcribe
p=pathlib.Path(os.environ['TEMP'])/'meeting-installer-silence.wav'
with wave.open(str(p),'wb') as f:
 f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(bytes(64000))
r=transcribe(p,language='en',diarize=True)
assert json.loads((r/'run.json').read_text())['state']=='complete'
print('Embedded runtime offline transcription passed')
'''
        subprocess.run([str(python), '-c', code], cwd=runtime, env=env, check=True)
        # Repair should keep user preferences and avoid duplicated PATH entries.
        models = Path(os.environ['LOCALAPPDATA']) / 'Meeting Transcriber/models'
        preferences = models / 'preferences.json'
        preferences.write_text('{"model":"small"}')
        sentinel = models / 'user-content.txt'
        sentinel.write_text('preserve')
        install('repair.log')
        assert user_path().lower().split(';').count(str(app).lower()) == 1
        assert preferences.read_text() == '{"model":"small"}'
        subprocess.run([str(app / 'unins000.exe'), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
                        '/LOG=' + str(OUT / 'uninstall.log')], env=env, check=True)
        # The original uninstaller process can exit before its temporary child.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            log = (OUT / 'uninstall.log').read_text(encoding='utf-8-sig', errors='replace')
            if 'Log closed.' in log:
                break
            time.sleep(0.5)
        else:
            raise AssertionError('Uninstaller did not finish within 60 seconds')
        assert user_path() == original_path, (user_path(), original_path)
        assert sentinel.read_text() == 'preserve'
        assert (models / 'small/model.bin').is_file()
        assert not command.exists()
        print('Install, offline inference, repair, PATH restoration and retained model data passed.')


if __name__ == '__main__':
    main()
